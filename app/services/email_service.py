"""
Email notification system using SMTP for high-scoring lots
"""

import logging
from dataclasses import dataclass
from datetime import datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Dict, List, Optional

import aiosmtplib

from app.core.config import settings
from app.models import BungalowCourtWithDetails, LenderMatchRead, LotWithScore
from app.models.bungalow_court import FinancialAnalysisResponse

logger = logging.getLogger(__name__)


@dataclass
class NotificationPreferences:
    """User notification preferences"""

    email: str
    min_score_threshold: float = 70.0
    max_price_threshold: Optional[int] = None
    preferred_zoning: List[str] = None
    daily_digest: bool = True
    instant_alerts: bool = True


class EmailNotificationService:
    """Service for sending email notifications about lot findings"""

    def __init__(self):
        self.smtp_host = settings.smtp_host
        self.smtp_port = settings.smtp_port
        self.smtp_user = settings.smtp_user
        self.smtp_password = settings.smtp_password
        self.from_email = settings.smtp_user
        self.to_email = settings.notify_email

    async def send_high_score_alert(self, lot_with_score: LotWithScore) -> bool:
        """Send immediate alert for high-scoring lot"""
        if not self._can_send_email():
            logger.warning("Email not configured, skipping notification")
            return False

        try:
            subject = f"🏠 High-Scoring Lot Found: {lot_with_score.address}"

            html_content = await self._generate_lot_alert_html(lot_with_score)
            text_content = await self._generate_lot_alert_text(lot_with_score)

            success = await self._send_email(subject, text_content, html_content)

            if success:
                logger.info(f"Sent high-score alert for lot {lot_with_score.id}")

            return success

        except Exception as e:
            logger.error(f"Error sending high-score alert: {e}")
            return False

    async def send_daily_digest(self, lots_with_scores: List[LotWithScore]) -> bool:
        """Send daily digest of all scored lots"""
        if not self._can_send_email() or not lots_with_scores:
            return False

        try:
            today = datetime.now().strftime("%B %d, %Y")
            subject = f"📊 Daily Lot Digest - {today} ({len(lots_with_scores)} lots)"

            html_content = await self._generate_digest_html(lots_with_scores)
            text_content = await self._generate_digest_text(lots_with_scores)

            success = await self._send_email(subject, text_content, html_content)

            if success:
                logger.info(f"Sent daily digest with {len(lots_with_scores)} lots")

            return success

        except Exception as e:
            logger.error(f"Error sending daily digest: {e}")
            return False

    async def send_bungalow_analysis_alert(
        self,
        analysis: BungalowCourtWithDetails,
        financial_analysis: FinancialAnalysisResponse,
    ) -> bool:
        """Send alert for promising bungalow court analysis"""
        if not self._can_send_email():
            logger.warning(
                "Email not configured, skipping bungalow analysis notification"
            )
            return False

        try:
            subject = f"🏘️ Bungalow Court Opportunity: {analysis.unit_count} units, DSCR {financial_analysis.debt_service_coverage_ratio:.2f}"

            html_content = await self._generate_bungalow_analysis_html(
                analysis, financial_analysis
            )
            text_content = await self._generate_bungalow_analysis_text(
                analysis, financial_analysis
            )

            success = await self._send_email(subject, text_content, html_content)

            if success:
                logger.info(f"Sent bungalow analysis alert for analysis {analysis.id}")

            return success

        except Exception as e:
            logger.error(f"Error sending bungalow analysis alert: {e}")
            return False

    async def send_lender_match_notification(
        self, analysis: BungalowCourtWithDetails, lender_matches: List[LenderMatchRead]
    ) -> bool:
        """Send notification about matched lenders"""
        if not self._can_send_email() or not lender_matches:
            return False

        try:
            top_lenders = sorted(
                lender_matches, key=lambda x: x.match_score, reverse=True
            )[:5]
            subject = f"💰 {len(top_lenders)} Lender Matches for Bungalow Court Project"

            html_content = await self._generate_lender_match_html(analysis, top_lenders)
            text_content = await self._generate_lender_match_text(analysis, top_lenders)

            success = await self._send_email(subject, text_content, html_content)

            if success:
                logger.info(
                    f"Sent lender match notification with {len(top_lenders)} lenders"
                )

            return success

        except Exception as e:
            logger.error(f"Error sending lender match notification: {e}")
            return False

    async def send_weekly_summary(self, summary_data: Dict) -> bool:
        """Send weekly summary report"""
        if not self._can_send_email():
            return False

        try:
            subject = (
                f"📈 Weekly Lot Summary - {summary_data.get('week_range', 'This Week')}"
            )

            html_content = await self._generate_summary_html(summary_data)
            text_content = await self._generate_summary_text(summary_data)

            success = await self._send_email(subject, text_content, html_content)

            if success:
                logger.info("Sent weekly summary report")

            return success

        except Exception as e:
            logger.error(f"Error sending weekly summary: {e}")
            return False

    async def _send_email(
        self, subject: str, text_content: str, html_content: Optional[str] = None
    ) -> bool:
        """Send email using aiosmtplib"""
        try:
            message = MIMEMultipart("alternative")
            message["Subject"] = subject
            message["From"] = self.from_email
            message["To"] = self.to_email

            text_part = MIMEText(text_content, "plain")
            message.attach(text_part)

            if html_content:
                html_part = MIMEText(html_content, "html")
                message.attach(html_part)

            await aiosmtplib.send(
                message,
                hostname=self.smtp_host,
                port=self.smtp_port,
                start_tls=True,
                username=self.smtp_user,
                password=self.smtp_password,
            )

            return True

        except Exception as e:
            logger.error(f"Failed to send email: {e}")
            return False

    async def _generate_lot_alert_html(self, lot_with_score: LotWithScore) -> str:
        """Generate HTML content for individual lot alert"""
        score = lot_with_score.latest_score
        zoning = lot_with_score.zoning_data[0] if lot_with_score.zoning_data else None

        if score:
            score_class = (
                "score-high"
                if score.total_score >= 80
                else "score-medium"
                if score.total_score >= 60
                else "score-low"
            )
            score_details_html = f"""<p class="{score_class}">
                    Total Score: {score.total_score:.1f}/100
                </p>
                <p><strong>VA Loan Eligible:</strong> {'✅ Yes' if score.va_loan_eligible else '❌ No'}</p>
                <p><strong>Tiny House Eligible:</strong> {'✅ Yes' if score.tiny_house_eligible else '❌ No'}</p>
                <p><strong>Estimated Total Cost:</strong> ${score.estimated_total_cost:,}</p>"""

            passed_html = "".join(
                [f"<li>{check}</li>" for check in score.passed_checks]
            )
            failed_html = (
                "<h4 class='failed'>❌ Failed Checks:</h4><ul>"
                + "".join([f"<li>{check}</li>" for check in score.failed_checks])
                + "</ul>"
                if score.failed_checks
                else ""
            )
            warnings_html = (
                "<h4 class='warning'>⚠️ Warnings:</h4><ul>"
                + "".join([f"<li>{warning}</li>" for warning in score.warnings])
                + "</ul>"
                if score.warnings
                else ""
            )
            checks_html = f"""<h4 class="passed">✅ Passed Checks:</h4>
                <ul>
                    {passed_html}
                </ul>

                {failed_html}

                {warnings_html}"""
        else:
            score_details_html = "<p>No score available yet.</p>"
            checks_html = ""

        html = f"""
        <html>
        <head>
            <style>
                body {{ font-family: Arial, sans-serif; margin: 20px; }}
                .header {{ background-color: #2e7d32; color: white; padding: 15px; border-radius: 5px; }}
                .lot-info {{ background-color: #f5f5f5; padding: 15px; margin: 10px 0; border-radius: 5px; }}
                .score-high {{ color: #2e7d32; font-weight: bold; font-size: 18px; }}
                .score-medium {{ color: #f57c00; font-weight: bold; font-size: 18px; }}
                .score-low {{ color: #d32f2f; font-weight: bold; font-size: 18px; }}
                .details {{ margin: 10px 0; }}
                .checks {{ margin: 10px 0; }}
                .passed {{ color: #2e7d32; }}
                .failed {{ color: #d32f2f; }}
                .warning {{ color: #f57c00; }}
            </style>
        </head>
        <body>
            <div class="header">
                <h1>🏠 High-Scoring Lot Found!</h1>
            </div>

            <div class="lot-info">
                <h2>{lot_with_score.address}</h2>
                <p><strong>Price:</strong> ${lot_with_score.price:,}</p>
                <p><strong>Size:</strong> {lot_with_score.acres:.2f} acres</p>
                {f'<p><strong>Zoning:</strong> {zoning.zoning_district}</p>' if zoning else ''}
            </div>

            <div class="details">
                <h3>Score Details</h3>
                {score_details_html}
            </div>

            <div class="checks">
                <h3>Evaluation Results</h3>

                {checks_html}
            </div>

            <div class="details">
                <p><strong>Source:</strong> <a href="{lot_with_score.source_url}" target="_blank">View Original Listing</a></p>
                <p><strong>Found on:</strong> {lot_with_score.last_seen.strftime('%B %d, %Y at %I:%M %p')}</p>
            </div>

            <hr>
            <p style="color: #666; font-size: 12px;">
                This alert was generated by the Tiny House Lot Finder system.
            </p>
        </body>
        </html>
        """

        return html

    async def _generate_lot_alert_text(self, lot_with_score: LotWithScore) -> str:
        """Generate text content for individual lot alert"""
        score = lot_with_score.latest_score
        zoning = lot_with_score.zoning_data[0] if lot_with_score.zoning_data else None

        if score:
            failed_section = (
                f"FAILED CHECKS:{chr(10)}"
                + chr(10).join([f"• {check}" for check in score.failed_checks])
                if score.failed_checks
                else ""
            )
            warnings_section = (
                f"WARNINGS:{chr(10)}"
                + chr(10).join([f"• {warning}" for warning in score.warnings])
                if score.warnings
                else ""
            )
            score_section = f"""SCORE DETAILS:
Total Score: {score.total_score:.1f}/100
VA Loan Eligible: {'Yes' if score.va_loan_eligible else 'No'}
Tiny House Eligible: {'Yes' if score.tiny_house_eligible else 'No'}
Estimated Total Cost: ${score.estimated_total_cost:,}

PASSED CHECKS:
{chr(10).join([f'• {check}' for check in score.passed_checks])}

{failed_section}

{warnings_section}"""
        else:
            score_section = "SCORE DETAILS:\nNo score available yet."

        text = f"""
HIGH-SCORING LOT FOUND!

Address: {lot_with_score.address}
Price: ${lot_with_score.price:,}
Size: {lot_with_score.acres:.2f} acres
{f'Zoning: {zoning.zoning_district}' if zoning else ''}

{score_section}

Source: {lot_with_score.source_url}
Found on: {lot_with_score.last_seen.strftime('%B %d, %Y at %I:%M %p')}

---
This alert was generated by the Tiny House Lot Finder system.
        """.strip()

        return text

    async def _generate_digest_html(self, lots_with_scores: List[LotWithScore]) -> str:
        """Generate HTML content for daily digest"""
        # Sort by score descending
        sorted_lots = sorted(
            lots_with_scores,
            key=lambda x: x.latest_score.total_score if x.latest_score else 0,
            reverse=True,
        )

        # Get summary stats
        total_lots = len(sorted_lots)
        high_score_lots = [
            lot
            for lot in sorted_lots
            if lot.latest_score and lot.latest_score.total_score >= 80
        ]
        va_eligible_lots = [
            lot
            for lot in sorted_lots
            if lot.latest_score and lot.latest_score.va_loan_eligible
        ]

        html = f"""
        <html>
        <head>
            <style>
                body {{ font-family: Arial, sans-serif; margin: 20px; }}
                .header {{ background-color: #1976d2; color: white; padding: 15px; border-radius: 5px; }}
                .summary {{ background-color: #e3f2fd; padding: 15px; margin: 10px 0; border-radius: 5px; }}
                .lot-item {{ background-color: #f5f5f5; padding: 10px; margin: 5px 0; border-radius: 3px; border-left: 4px solid #ddd; }}
                .lot-item.high-score {{ border-left-color: #2e7d32; }}
                .lot-item.medium-score {{ border-left-color: #f57c00; }}
                .lot-item.low-score {{ border-left-color: #d32f2f; }}
                .score {{ font-weight: bold; }}
            </style>
        </head>
        <body>
            <div class="header">
                <h1>📊 Daily Lot Digest</h1>
                <p>{datetime.now().strftime('%B %d, %Y')}</p>
            </div>

            <div class="summary">
                <h3>Summary</h3>
                <p><strong>Total Lots Evaluated:</strong> {total_lots}</p>
                <p><strong>High-Scoring Lots (80+):</strong> {len(high_score_lots)}</p>
                <p><strong>VA Loan Eligible:</strong> {len(va_eligible_lots)}</p>
            </div>

            <h3>Lot Details</h3>
        """

        for lot in sorted_lots[:20]:  # Limit to top 20
            score = lot.latest_score
            score_class = (
                "high-score"
                if score.total_score >= 80
                else "medium-score"
                if score.total_score >= 60
                else "low-score"
            )

            html += f"""
            <div class="lot-item {score_class}">
                <h4>{lot.address}</h4>
                <p><strong>Score:</strong> <span class="score">{score.total_score:.1f}/100</span> |
                   <strong>Price:</strong> ${lot.price:,} |
                   <strong>Size:</strong> {lot.acres:.2f} acres</p>
                <p>VA Eligible: {'✅' if score.va_loan_eligible else '❌'} |
                   Tiny House Eligible: {'✅' if score.tiny_house_eligible else '❌'}</p>
                <p><a href="{lot.source_url}" target="_blank">View Listing</a></p>
            </div>
            """

        html += """
            <hr>
            <p style="color: #666; font-size: 12px;">
                This digest was generated by the Tiny House Lot Finder system.
            </p>
        </body>
        </html>
        """

        return html

    async def _generate_digest_text(self, lots_with_scores: List[LotWithScore]) -> str:
        """Generate text content for daily digest"""
        sorted_lots = sorted(
            lots_with_scores,
            key=lambda x: x.latest_score.total_score if x.latest_score else 0,
            reverse=True,
        )

        total_lots = len(sorted_lots)
        high_score_lots = [
            lot
            for lot in sorted_lots
            if lot.latest_score and lot.latest_score.total_score >= 80
        ]
        va_eligible_lots = [
            lot
            for lot in sorted_lots
            if lot.latest_score and lot.latest_score.va_loan_eligible
        ]

        text = f"""
DAILY LOT DIGEST - {datetime.now().strftime('%B %d, %Y')}

SUMMARY:
• Total Lots Evaluated: {total_lots}
• High-Scoring Lots (80+): {len(high_score_lots)}
• VA Loan Eligible: {len(va_eligible_lots)}

TOP LOTS:
        """

        for i, lot in enumerate(sorted_lots[:10], 1):  # Top 10
            score = lot.latest_score
            text += f"""
{i}. {lot.address}
   Score: {score.total_score:.1f}/100 | Price: ${lot.price:,} | Size: {lot.acres:.2f} acres
   VA Eligible: {'Yes' if score.va_loan_eligible else 'No'} | Tiny House Eligible: {'Yes' if score.tiny_house_eligible else 'No'}
   Link: {lot.source_url}
            """

        text += """

---
This digest was generated by the Tiny House Lot Finder system.
        """

        return text.strip()

    async def _generate_summary_html(self, summary_data: Dict) -> str:
        """Generate HTML for weekly summary"""
        return f"""
        <html>
        <body>
            <h1>📈 Weekly Summary</h1>
            <p>Week: {summary_data.get('week_range', 'N/A')}</p>
            <p>Lots Found: {summary_data.get('total_lots', 0)}</p>
            <p>High Scorers: {summary_data.get('high_score_count', 0)}</p>
            <p>Average Score: {summary_data.get('avg_score', 0):.1f}</p>
        </body>
        </html>
        """

    async def _generate_summary_text(self, summary_data: Dict) -> str:
        """Generate text for weekly summary"""
        return f"""
WEEKLY SUMMARY

Week: {summary_data.get('week_range', 'N/A')}
Lots Found: {summary_data.get('total_lots', 0)}
High Scorers: {summary_data.get('high_score_count', 0)}
Average Score: {summary_data.get('avg_score', 0):.1f}
        """.strip()

    def _can_send_email(self) -> bool:
        """Check if email configuration is valid"""
        return all(
            [
                self.smtp_user,
                self.smtp_password,
                self.to_email,
                self.smtp_host,
                self.smtp_port,
            ]
        )

    async def _generate_bungalow_analysis_html(
        self,
        analysis: BungalowCourtWithDetails,
        financial_analysis: FinancialAnalysisResponse,
    ) -> str:
        """Generate HTML content for bungalow court analysis alert"""
        html = f"""
        <html>
        <head>
            <style>
                body {{ font-family: Arial, sans-serif; margin: 20px; }}
                .header {{ background-color: #4a90e2; color: white; padding: 15px; border-radius: 5px; }}
                .analysis-info {{ background-color: #f0f8ff; padding: 15px; margin: 10px 0; border-radius: 5px; }}
                .financial-metrics {{ background-color: #f5f5f5; padding: 15px; margin: 10px 0; border-radius: 5px; }}
                .metric-good {{ color: #2e7d32; font-weight: bold; }}
                .metric-warning {{ color: #f57c00; font-weight: bold; }}
                .metric-poor {{ color: #d32f2f; font-weight: bold; }}
            </style>
        </head>
        <body>
            <div class="header">
                <h1>🏘️ Bungalow Court Development Opportunity</h1>
            </div>

            <div class="analysis-info">
                <h2>Development Overview</h2>
                <p><strong>Development Type:</strong> {analysis.development_type.value}</p>
                <p><strong>Unit Count:</strong> {analysis.unit_count} units</p>
                <p><strong>Unit Size:</strong> {analysis.unit_size_sqft} sq ft each</p>
                <p><strong>Total Development Size:</strong> {analysis.total_development_sqft:,} sq ft</p>
                <p><strong>Estimated Monthly Rental Income:</strong> ${analysis.estimated_rental_income:,}</p>
            </div>

            <div class="financial-metrics">
                <h3>Financial Metrics</h3>
                <p><strong>Total Development Cost:</strong> ${financial_analysis.total_development_cost:,}</p>
                <p><strong>Monthly Net Operating Income:</strong> ${financial_analysis.monthly_net_operating_income:,}</p>
                <p><strong>Annual NOI:</strong> ${financial_analysis.annual_net_operating_income:,}</p>

                <p><strong>Debt Service Coverage Ratio:</strong>
                    <span class="{'metric-good' if financial_analysis.debt_service_coverage_ratio >= 1.25 else 'metric-warning' if financial_analysis.debt_service_coverage_ratio >= 1.0 else 'metric-poor'}">
                        {financial_analysis.debt_service_coverage_ratio:.2f}
                    </span>
                </p>

                <p><strong>Cash-on-Cash Return:</strong>
                    <span class="{'metric-good' if financial_analysis.cash_on_cash_return >= 0.12 else 'metric-warning' if financial_analysis.cash_on_cash_return >= 0.08 else 'metric-poor'}">
                        {financial_analysis.cash_on_cash_return:.1%}
                    </span>
                </p>

                <p><strong>VA Loan Compatible:</strong> {'✅ Yes' if financial_analysis.va_loan_compatible else '❌ No'}</p>
            </div>

            <div class="analysis-info">
                <h3>Financing Options</h3>
                <p><strong>Recommended Loan Amount:</strong> ${financial_analysis.recommended_loan_amount:,}</p>
                <p><strong>Estimated Monthly Payment:</strong> ${financial_analysis.estimated_monthly_payment:,}</p>
                <p><strong>Loan-to-Value Ratio:</strong> {financial_analysis.loan_to_value_ratio:.1%}</p>
            </div>

            {f'<div class="analysis-info"><h3>Risk Factors</h3><ul>{"".join([f"<li>{risk}</li>" for risk in financial_analysis.risk_factors])}</ul></div>' if financial_analysis.risk_factors else ''}

            <hr>
            <p style="color: #666; font-size: 12px;">
                This analysis was generated by the Enhanced Brookhaven Bungalow Court system.
            </p>
        </body>
        </html>
        """

        return html

    async def _generate_bungalow_analysis_text(
        self,
        analysis: BungalowCourtWithDetails,
        financial_analysis: FinancialAnalysisResponse,
    ) -> str:
        """Generate text content for bungalow court analysis alert"""
        text = f"""
BUNGALOW COURT DEVELOPMENT OPPORTUNITY

DEVELOPMENT OVERVIEW:
Development Type: {analysis.development_type.value}
Unit Count: {analysis.unit_count} units
Unit Size: {analysis.unit_size_sqft} sq ft each
Total Development Size: {analysis.total_development_sqft:,} sq ft
Estimated Monthly Rental Income: ${analysis.estimated_rental_income:,}

FINANCIAL METRICS:
Total Development Cost: ${financial_analysis.total_development_cost:,}
Monthly Net Operating Income: ${financial_analysis.monthly_net_operating_income:,}
Annual NOI: ${financial_analysis.annual_net_operating_income:,}
Debt Service Coverage Ratio: {financial_analysis.debt_service_coverage_ratio:.2f}
Cash-on-Cash Return: {financial_analysis.cash_on_cash_return:.1%}
VA Loan Compatible: {'Yes' if financial_analysis.va_loan_compatible else 'No'}

FINANCING OPTIONS:
Recommended Loan Amount: ${financial_analysis.recommended_loan_amount:,}
Estimated Monthly Payment: ${financial_analysis.estimated_monthly_payment:,}
Loan-to-Value Ratio: {financial_analysis.loan_to_value_ratio:.1%}

{f'RISK FACTORS:{chr(10)}{chr(10).join([f"• {risk}" for risk in financial_analysis.risk_factors])}' if financial_analysis.risk_factors else ''}

---
This analysis was generated by the Enhanced Brookhaven Bungalow Court system.
        """.strip()

        return text

    async def _generate_lender_match_html(
        self, analysis: BungalowCourtWithDetails, lender_matches: List[LenderMatchRead]
    ) -> str:
        """Generate HTML content for lender match notification"""
        html = f"""
        <html>
        <head>
            <style>
                body {{ font-family: Arial, sans-serif; margin: 20px; }}
                .header {{ background-color: #2e7d32; color: white; padding: 15px; border-radius: 5px; }}
                .lender-item {{ background-color: #f5f5f5; padding: 15px; margin: 10px 0; border-radius: 5px; border-left: 4px solid #ddd; }}
                .lender-item.recommended {{ border-left-color: #2e7d32; }}
                .match-score {{ font-weight: bold; font-size: 16px; }}
                .lender-details {{ margin: 10px 0; }}
            </style>
        </head>
        <body>
            <div class="header">
                <h1>💰 Lender Matches for Your Bungalow Court Project</h1>
                <p>{analysis.unit_count} units • ${analysis.estimated_rental_income:,}/month rental income</p>
            </div>

            <h3>Top Lender Matches</h3>
        """

        for lender_match in lender_matches:
            lender = lender_match.lender
            class_name = "recommended" if lender_match.recommended else ""

            html += f"""
            <div class="lender-item {class_name}">
                <h4>{lender.name} {'🌟' if lender_match.recommended else ''}</h4>
                <p class="match-score">Match Score: {lender_match.match_score:.1f}/100</p>

                <div class="lender-details">
                    <p><strong>Lender Type:</strong> {lender.lender_type.value}</p>
                    <p><strong>VA Approved:</strong> {'✅ Yes' if lender.va_approved else '❌ No'}</p>
                    <p><strong>Specializes in Multi-Unit:</strong> {'✅ Yes' if lender.specializes_multi_unit else '❌ No'}</p>

                    {f'<p><strong>Loan Range:</strong> ${lender.min_loan_amount:,} - ${lender.max_loan_amount:,}</p>' if lender.min_loan_amount and lender.max_loan_amount else ''}

                    {f'<p><strong>Interest Rate Range:</strong> {lender.interest_rate_range_low:.2f}% - {lender.interest_rate_range_high:.2f}%</p>' if lender.interest_rate_range_low and lender.interest_rate_range_high else ''}

                    {f'<p><strong>Processing Time:</strong> {lender.processing_time_days} days</p>' if lender.processing_time_days else ''}

                    {f'<p><strong>Customer Rating:</strong> {lender.customer_rating}/5 ⭐</p>' if lender.customer_rating else ''}

                    <p><strong>Pre-qualification Likelihood:</strong> {lender_match.pre_qualification_likelihood.title()}</p>
                </div>

                <div class="lender-details">
                    <h5>Match Reasons:</h5>
                    <ul>
                        {''.join([f'<li>{reason}</li>' for reason in lender_match.match_reasons])}
                    </ul>

                    {f'<h5>Potential Issues:</h5><ul>{"".join([f"<li>{factor}</li>" for factor in lender_match.disqualifying_factors])}</ul>' if lender_match.disqualifying_factors else ''}
                </div>

                <div class="lender-details">
                    <p><strong>Contact:</strong>
                        {lender.contact_info.get('phone', 'N/A')} |
                        <a href="http://{lender.contact_info.get('website', '').replace('www.', '')}" target="_blank">{lender.contact_info.get('website', 'N/A')}</a>
                    </p>
                </div>
            </div>
            """

        html += """
            <hr>
            <p style="color: #666; font-size: 12px;">
                This lender matching was generated by the Enhanced Brookhaven Bungalow Court system.
            </p>
        </body>
        </html>
        """

        return html

    async def _generate_lender_match_text(
        self, analysis: BungalowCourtWithDetails, lender_matches: List[LenderMatchRead]
    ) -> str:
        """Generate text content for lender match notification"""
        text = f"""
LENDER MATCHES FOR YOUR BUNGALOW COURT PROJECT

Project: {analysis.unit_count} units • ${analysis.estimated_rental_income:,}/month rental income

TOP LENDER MATCHES:
        """

        for i, lender_match in enumerate(lender_matches, 1):
            lender = lender_match.lender

            text += f"""
{i}. {lender.name} {'⭐ RECOMMENDED' if lender_match.recommended else ''}
   Match Score: {lender_match.match_score:.1f}/100
   Lender Type: {lender.lender_type.value}
   VA Approved: {'Yes' if lender.va_approved else 'No'}
   Multi-Unit Specialist: {'Yes' if lender.specializes_multi_unit else 'No'}

   {f'Loan Range: ${lender.min_loan_amount:,} - ${lender.max_loan_amount:,}' if lender.min_loan_amount and lender.max_loan_amount else ''}
   {f'Rate Range: {lender.interest_rate_range_low:.2f}% - {lender.interest_rate_range_high:.2f}%' if lender.interest_rate_range_low and lender.interest_rate_range_high else ''}
   {f'Processing: {lender.processing_time_days} days' if lender.processing_time_days else ''}
   {f'Rating: {lender.customer_rating}/5' if lender.customer_rating else ''}

   Pre-qualification Likelihood: {lender_match.pre_qualification_likelihood.title()}

   Match Reasons:
   {chr(10).join([f'   • {reason}' for reason in lender_match.match_reasons])}

   {f'Potential Issues:{chr(10)}{chr(10).join([f"   • {factor}" for factor in lender_match.disqualifying_factors])}' if lender_match.disqualifying_factors else ''}

   Contact: {lender.contact_info.get('phone', 'N/A')} | {lender.contact_info.get('website', 'N/A')}
            """

        text += """

---
This lender matching was generated by the Enhanced Brookhaven Bungalow Court system.
        """

        return text.strip()


# Global notification service instance
notification_service = EmailNotificationService()
