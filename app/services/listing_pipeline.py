"""
Post-scrape pipeline: normalize, dedupe, enrich, and persist listings.
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Dict, List, Optional

from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from app.models import Lot, LotScore, LotWithScore, ScoreStatus, ZoningData
from app.scrapers.listings_scraper import scraping_service
from app.scrapers.normalized_record import NormalizedListingRecord
from app.services.deduplication_service import MergedListing, deduplication_service
from app.services.enrichment_service import enrichment_service
from app.services.rules_engine import rules_engine

logger = logging.getLogger(__name__)


class ListingPipelineService:
    """Orchestrates scrape -> dedupe -> enrich -> persist."""

    async def scrape_normalized(
        self, search_params: Optional[Dict] = None
    ) -> List[NormalizedListingRecord]:
        return await scraping_service.scrape_all_normalized(search_params)

    async def run_pipeline(
        self,
        session: AsyncSession,
        search_params: Optional[Dict] = None,
        correlation_id: str = "pipeline",
    ) -> Dict[str, Any]:
        records = await self.scrape_normalized(search_params)
        merged = await deduplication_service.dedupe(records)

        stats = {
            "raw_records": len(records),
            "merged_lots": len(merged),
            "new_lots": 0,
            "updated_lots": 0,
            "enriched_lots": 0,
            "scored_lots": 0,
            "high_score_lots": [],
        }

        for item in merged:
            try:
                result = await self._persist_merged(
                    session, item, correlation_id=correlation_id
                )
                if result["created"]:
                    stats["new_lots"] += 1
                else:
                    stats["updated_lots"] += 1
                if result["enriched"]:
                    stats["enriched_lots"] += 1
                if result["scored"]:
                    stats["scored_lots"] += 1
                if result.get("high_score"):
                    stats["high_score_lots"].append(result["high_score"])
            except Exception as exc:
                logger.error(
                    "Pipeline persist failed for %s: %s",
                    item.canonical.address_raw,
                    exc,
                    extra={"correlation_id": correlation_id},
                )
                await session.rollback()

        return stats

    async def _persist_merged(
        self,
        session: AsyncSession,
        merged: MergedListing,
        correlation_id: str = "pipeline",
    ) -> Dict[str, Any]:
        record = merged.canonical
        enrichment = await enrichment_service.enrich_record(record)

        lot = await self._find_existing_lot(session, record, enrichment.parcel_id)
        created = lot is None

        if lot is None:
            lot = Lot(
                address=record.display_address(),
                price=record.price or enrichment.official_price or 0,
                acres=record.lot_acres or enrichment.official_acreage or 0.0,
                source_url=record.listing_url,
                source_platform=record.source,
                lat=enrichment.lat,
                lon=enrichment.lon,
                description=record.title,
                mls_id=enrichment.parcel_id or record.parcel_id,
                parcel_id=enrichment.parcel_id or record.parcel_id,
                source_urls=merged.source_urls,
                is_tax_sale=enrichment.is_tax_sale,
                is_county_owned=enrichment.is_county_owned,
                city=record.city,
                county=record.county,
                state=record.state,
                zip_code=record.zip,
            )
            session.add(lot)
        else:
            lot.last_seen = datetime.utcnow()
            lot.price = record.price or lot.price
            if record.lot_acres:
                lot.acres = record.lot_acres
            lot.source_urls = self._merge_source_urls(
                lot.source_urls, merged.source_urls
            )
            if enrichment.parcel_id:
                lot.parcel_id = enrichment.parcel_id
                lot.mls_id = enrichment.parcel_id
            lot.is_tax_sale = enrichment.is_tax_sale or lot.is_tax_sale
            lot.is_county_owned = enrichment.is_county_owned or lot.is_county_owned
            if enrichment.lat and enrichment.lon:
                lot.lat = enrichment.lat
                lot.lon = enrichment.lon

        await session.commit()
        await session.refresh(lot)

        zoning_data = await self._upsert_zoning(session, lot, enrichment)
        high_score = await self._score_lot(session, lot, zoning_data)

        return {
            "created": created,
            "enriched": bool(enrichment.sources_used),
            "scored": high_score is not None,
            "high_score": high_score,
            "lot_id": lot.id,
        }

    async def _find_existing_lot(
        self,
        session: AsyncSession,
        record: NormalizedListingRecord,
        parcel_id: Optional[str],
    ) -> Optional[Lot]:
        if parcel_id:
            query = select(Lot).where(Lot.parcel_id == parcel_id)
            result = await session.execute(query)
            existing = result.scalars().first()
            if existing:
                return existing

        query = select(Lot).where(Lot.address == record.display_address())
        result = await session.execute(query)
        return result.scalars().first()

    def _merge_source_urls(
        self,
        existing: Optional[List[Dict]],
        incoming: List[Dict],
    ) -> List[Dict]:
        merged = list(existing or [])
        seen = {item.get("url") for item in merged}
        for entry in incoming:
            if entry.get("url") not in seen:
                merged.append(entry)
                seen.add(entry.get("url"))
        return merged

    async def _upsert_zoning(
        self, session: AsyncSession, lot: Lot, enrichment
    ) -> Optional[ZoningData]:
        query = select(ZoningData).where(ZoningData.lot_id == lot.id)
        result = await session.execute(query)
        existing = result.scalars().first()

        if not enrichment.zoning and not enrichment.land_use_code:
            return existing

        zoning_district = (
            enrichment.zoning.zoning_district
            if enrichment.zoning
            else enrichment.land_use_code or "UNKNOWN"
        )
        overlay = enrichment.zoning.overlay_district if enrichment.zoning else None
        lot_area = enrichment.official_acreage
        if lot_area and existing and existing.lot_area_sqft:
            lot_area_sqft = existing.lot_area_sqft
        elif lot_area:
            lot_area_sqft = lot_area * 43560.0
        else:
            lot_area_sqft = (
                enrichment.zoning.lot_area_sqft if enrichment.zoning else None
            )

        if existing:
            existing.zoning_district = zoning_district
            existing.overlay_district = overlay
            existing.parcel_id = enrichment.parcel_id or existing.parcel_id
            if lot_area_sqft:
                existing.lot_area_sqft = lot_area_sqft
            await session.commit()
            await session.refresh(existing)
            return existing

        zoning_data = ZoningData(
            lot_id=lot.id,
            zoning_district=zoning_district,
            overlay_district=overlay,
            lot_area_sqft=lot_area_sqft,
            parcel_id=enrichment.parcel_id,
            raw_response=str(enrichment.raw),
        )
        session.add(zoning_data)
        await session.commit()
        await session.refresh(zoning_data)
        return zoning_data

    async def _score_lot(
        self,
        session: AsyncSession,
        lot: Lot,
        zoning_data: Optional[ZoningData],
    ) -> Optional[LotWithScore]:
        scoring_result = await rules_engine.evaluate_lot(lot, zoning_data)
        lot_score = LotScore(
            lot_id=lot.id,
            total_score=scoring_result.total_score,
            status=scoring_result.status,
            zoning_score=scoring_result.individual_scores.get("zoning", 0),
            price_score=scoring_result.individual_scores.get("budget", 0),
            size_score=scoring_result.individual_scores.get("size", 0),
            location_score=scoring_result.individual_scores.get("location", 0),
            va_loan_eligible=scoring_result.va_loan_eligible,
            tiny_house_eligible=scoring_result.tiny_house_eligible,
            passed_checks=scoring_result.passed_checks,
            failed_checks=scoring_result.failed_checks,
            warnings=scoring_result.warnings,
            estimated_total_cost=scoring_result.estimated_total_cost,
            estimated_build_cost=scoring_result.estimated_build_cost,
        )
        session.add(lot_score)
        await session.commit()
        await session.refresh(lot_score)

        if (
            scoring_result.total_score >= 80
            and scoring_result.status == ScoreStatus.PASSED
        ):
            lot_payload = lot.model_dump() if hasattr(lot, "model_dump") else lot.dict()
            return LotWithScore(
                **lot_payload,
                latest_score=lot_score,
                zoning_data=[zoning_data] if zoning_data else [],
            )
        return None


listing_pipeline = ListingPipelineService()
