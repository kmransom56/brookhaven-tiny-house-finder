/**
 * Brookhaven Bungalow Court - Main JavaScript Application
 * Handles all frontend interactions with the FastAPI backend
 */

// Configuration
const API_BASE = '/api/v1';
const MAP_CENTER = [33.8734, -84.3378]; // Brookhaven, GA
const MAP_ZOOM = 12;

// Global variables
let map = null;
let markersLayer = null;
let currentLots = [];
let charts = {};

// Application initialization
document.addEventListener('DOMContentLoaded', function() {
    console.log('Brookhaven Bungalow Court App Initializing...');
    
    // Initialize navigation
    initializeNavigation();
    
    // Initialize map
    initializeMap();
    
    // Load initial data
    loadDashboardData();
    loadLenders();
    
    // Set up event listeners
    setupEventListeners();
    
    // Check system health
    checkSystemHealth();

    loadScrapingPlatforms();
    
    console.log('App Initialization Complete');
});

// Navigation Management
function initializeNavigation() {
    const navLinks = document.querySelectorAll('.nav-link');
    
    navLinks.forEach(link => {
        link.addEventListener('click', function(e) {
            e.preventDefault();
            const targetSection = this.getAttribute('href').substring(1);
            showSection(targetSection);
            
            // Update active nav item
            navLinks.forEach(l => l.classList.remove('active'));
            this.classList.add('active');
        });
    });
}

function showSection(sectionId) {
    // Hide all sections
    document.querySelectorAll('.section').forEach(section => {
        section.classList.remove('active');
    });
    
    // Show target section
    const targetSection = document.getElementById(sectionId);
    if (targetSection) {
        targetSection.classList.add('active');
        
        // Special handling for map section
        if (sectionId === 'lots' && map) {
            setTimeout(() => {
                map.invalidateSize();
                loadLots();
            }, 100);
        }
        
        // Special handling for dashboard
        if (sectionId === 'dashboard') {
            refreshDashboard();
        }
    }
}

// Map Management
function initializeMap() {
    try {
        // Initialize Leaflet map
        map = L.map('map').setView(MAP_CENTER, MAP_ZOOM);
        
        // Add OpenStreetMap tiles
        L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
            attribution: '© OpenStreetMap contributors'
        }).addTo(map);
        
        // Initialize markers layer
        markersLayer = L.layerGroup().addTo(map);
        
        // Add Brookhaven city boundary (approximate)
        const brookhavenBounds = L.rectangle([
            [33.85, -84.36],
            [33.89, -84.31]
        ], {
            color: "#0066cc",
            weight: 2,
            opacity: 0.8,
            fillOpacity: 0.1
        }).addTo(map);
        
        console.log('Map initialized successfully');
    } catch (error) {
        console.error('Error initializing map:', error);
        showToast('Error', 'Failed to initialize map', 'error');
    }
}

function toggleMapView(viewType) {
    const buttons = document.querySelectorAll('.btn-group .btn');
    buttons.forEach(btn => btn.classList.remove('active'));
    
    let tileLayer;
    switch(viewType) {
        case 'satellite':
            tileLayer = L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}', {
                attribution: '© Esri'
            });
            break;
        case 'terrain':
            tileLayer = L.tileLayer('https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png', {
                attribution: '© OpenTopoMap contributors'
            });
            break;
        default:
            tileLayer = L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
                attribution: '© OpenStreetMap contributors'
            });
    }
    
    // Remove existing tile layers and add new one
    map.eachLayer(function(layer) {
        if (layer instanceof L.TileLayer) {
            map.removeLayer(layer);
        }
    });
    tileLayer.addTo(map);
}

function loadLotsOnMap() {
    if (!map || !markersLayer) return;
    
    // Clear existing markers
    markersLayer.clearLayers();
    
    currentLots.forEach(lot => {
        if (lot.lat && lot.lon && lot.latest_score) {
            const score = lot.latest_score.total_score;
            const markerColor = getScoreColor(score);
            
            const marker = L.marker([lot.lat, lot.lon], {
                icon: L.divIcon({
                    className: `lot-marker ${markerColor}`,
                    html: Math.round(score),
                    iconSize: [30, 30],
                    iconAnchor: [15, 15]
                })
            });
            
            // Create popup content
            const popupContent = createLotPopup(lot);
            marker.bindPopup(popupContent);
            
            // Add click handler
            marker.on('click', function() {
                selectLot(lot);
            });
            
            markersLayer.addLayer(marker);
        }
    });
}

function buildLotQueryParams() {
    const params = new URLSearchParams();
    params.set('limit', '100');

    const minScore = document.getElementById('min-score');
    if (minScore && minScore.value) {
        params.set('min_score', minScore.value);
    }

    const maxPrice = document.getElementById('max-price');
    if (maxPrice && maxPrice.value) {
        params.set('max_price', maxPrice.value);
    }

    const minAcres = document.getElementById('min-acres');
    if (minAcres && minAcres.value) {
        params.set('min_acres', minAcres.value);
    }

    const zoningFilter = document.getElementById('zoning-filter');
    if (zoningFilter && zoningFilter.value) {
        params.set('zoning_districts', zoningFilter.value);
    }

    const vaOnly = document.getElementById('va-only');
    if (vaOnly && vaOnly.checked) {
        params.set('va_eligible_only', 'true');
    }

    return params;
}

async function loadLots() {
    const resultsContainer = document.getElementById('lot-results');
    if (!resultsContainer) return;

    try {
        resultsContainer.innerHTML = `
            <div class="text-center">
                <div class="spinner-border" role="status">
                    <span class="visually-hidden">Loading lots...</span>
                </div>
                <p class="mt-2">Loading lots...</p>
            </div>
        `;

        const params = buildLotQueryParams();
        const response = await fetch(`${API_BASE}/lots?${params.toString()}`);
        if (!response.ok) {
            throw new Error(`Failed to load lots (${response.status})`);
        }

        currentLots = await response.json();
        updateLotResults(currentLots);
        loadLotsOnMap();
    } catch (error) {
        console.error('Error loading lots:', error);
        resultsContainer.innerHTML = `
            <div class="alert alert-danger mb-0">
                Failed to load lot results. Please try again.
            </div>
        `;
        showToast('Error', 'Failed to load lot results', 'error');
    }
}

function updateLotResults(lots) {
    const resultsContainer = document.getElementById('lot-results');
    if (!resultsContainer) return;

    if (!lots || lots.length === 0) {
        resultsContainer.innerHTML = `
            <div class="text-center text-muted">
                <i class="fas fa-search fa-2x mb-3"></i>
                <p>No lots match your filters.</p>
                <p class="small">Try adjusting filters or run a scraping job.</p>
            </div>
        `;
        return;
    }

    resultsContainer.innerHTML = '';

    lots.forEach(lot => {
        const score = lot.latest_score;
        const scoreValue = score ? score.total_score : 0;
        const scoreClass = score ? getScoreClass(scoreValue) : 'poor';

        const card = document.createElement('div');
        card.className = 'lot-result-card';
        card.dataset.lotId = lot.id;
        card.innerHTML = `
            <div class="d-flex justify-content-between align-items-start mb-2">
                <h6 class="mb-0">${lot.address || 'Unknown Address'}</h6>
                <span class="score-badge ${scoreClass}">${scoreValue.toFixed(1)}</span>
            </div>
            <div class="row small text-muted mb-2">
                <div class="col-6">$${lot.price?.toLocaleString() || 'N/A'}</div>
                <div class="col-6">${lot.acres ?? 'N/A'} acres</div>
            </div>
            <div class="small mb-2">
                <strong>Zoning:</strong> ${lot.zoning_data?.[0]?.zoning_district || 'Unknown'}
            </div>
            <div class="d-flex gap-2">
                <button class="btn btn-sm btn-primary" onclick="viewLotDetails(${lot.id})">
                    <i class="fas fa-eye"></i> View
                </button>
                <button class="btn btn-sm btn-outline-secondary" onclick="analyzeLot(${lot.id})">
                    <i class="fas fa-calculator"></i> Analyze
                </button>
            </div>
        `;

        card.addEventListener('click', function(event) {
            if (event.target.closest('button')) return;
            selectLot(lot);
        });

        resultsContainer.appendChild(card);
    });
}

function createLotPopup(lot) {
    const score = lot.latest_score;
    const scoreClass = getScoreClass(score.total_score);
    
    return `
        <div class="lot-popup">
            <h6 class="mb-2">${lot.address || 'Unknown Address'}</h6>
            <div class="mb-2">
                <span class="score-badge ${scoreClass}">${score.total_score.toFixed(1)}</span>
            </div>
            <div class="row">
                <div class="col-6">
                    <small><strong>Price:</strong><br>$${lot.price?.toLocaleString() || 'N/A'}</small>
                </div>
                <div class="col-6">
                    <small><strong>Size:</strong><br>${lot.acres} acres</small>
                </div>
            </div>
            <div class="mt-2">
                <small><strong>Zoning:</strong> ${lot.zoning_data?.[0]?.zoning_district || 'Unknown'}</small>
            </div>
            <div class="mt-2">
                ${score.va_loan_eligible ? '<span class="badge bg-success">VA Eligible</span>' : ''}
                ${score.tiny_house_eligible ? '<span class="badge bg-info">Tiny House OK</span>' : ''}
            </div>
            <div class="mt-2">
                <button class="btn btn-sm btn-primary" onclick="viewLotDetails(${lot.id})">
                    <i class="fas fa-eye"></i> View Details
                </button>
            </div>
        </div>
    `;
}

// Dashboard Management
async function loadDashboardData() {
    try {
        showLoading(true);
        
        // Load summary data
        const summaryResponse = await fetch(`${API_BASE}/report/summary`);
        if (!summaryResponse.ok) throw new Error('Failed to load summary');
        
        const summaryData = await summaryResponse.json();
        updateDashboardKPIs(summaryData);
        
        // Load top lots
        const topLotsResponse = await fetch(`${API_BASE}/lots/top-scored?limit=10&min_score=70`);
        if (!topLotsResponse.ok) throw new Error('Failed to load top lots');
        
        const topLots = await topLotsResponse.json();
        updateRecentLots(topLots);
        
        // Update charts
        updateDashboardCharts(summaryData, topLots);
        
    } catch (error) {
        console.error('Error loading dashboard data:', error);
        showToast('Error', 'Failed to load dashboard data', 'error');
    } finally {
        showLoading(false);
    }
}

function updateDashboardKPIs(data) {
    document.getElementById('total-lots').textContent = data.total_lots || '0';
    document.getElementById('high-score-lots').textContent = data.passed_lots || '0';
    document.getElementById('va-eligible-lots').textContent = data.passed_lots || '0'; // Approximation
    document.getElementById('average-score').textContent = data.average_score?.toFixed(1) || '0.0';
}

function updateRecentLots(lots) {
    const tbody = document.getElementById('recent-lots-body');
    tbody.innerHTML = '';
    
    if (lots.length === 0) {
        tbody.innerHTML = `
            <tr>
                <td colspan="7" class="text-center text-muted">
                    No high-scoring lots found. Try running a scraping job to find more properties.
                </td>
            </tr>
        `;
        return;
    }
    
    lots.forEach(lot => {
        const score = lot.latest_score;
        const scoreClass = getScoreClass(score.total_score);
        
        const row = document.createElement('tr');
        row.innerHTML = `
            <td>
                <div class="fw-bold">${lot.address || 'Unknown Address'}</div>
                <small class="text-muted">${lot.zoning_data?.[0]?.zoning_district || 'Unknown Zone'}</small>
            </td>
            <td>
                <span class="score-badge ${scoreClass}">${score.total_score.toFixed(1)}</span>
            </td>
            <td>$${lot.price?.toLocaleString() || 'N/A'}</td>
            <td>${lot.acres} acres</td>
            <td>${lot.zoning_data?.[0]?.zoning_district || 'Unknown'}</td>
            <td>
                ${score.va_loan_eligible ? 
                    '<span class="badge bg-success">Yes</span>' : 
                    '<span class="badge bg-secondary">No</span>'
                }
            </td>
            <td>
                <button class="btn btn-sm btn-primary" onclick="viewLotDetails(${lot.id})">
                    <i class="fas fa-eye"></i> View
                </button>
                <button class="btn btn-sm btn-outline-secondary" onclick="analyzeLot(${lot.id})">
                    <i class="fas fa-calculator"></i> Analyze
                </button>
            </td>
        `;
        tbody.appendChild(row);
    });
}

function updateDashboardCharts(summaryData, topLots) {
    // Score Distribution Chart
    if (charts.scoreChart) {
        charts.scoreChart.destroy();
    }
    
    const scoreCtx = document.getElementById('scoreChart').getContext('2d');
    charts.scoreChart = new Chart(scoreCtx, {
        type: 'bar',
        data: {
            labels: ['0-20', '21-40', '41-60', '61-80', '81-100'],
            datasets: [{
                label: 'Number of Lots',
                data: calculateScoreDistribution(topLots),
                backgroundColor: [
                    '#dc3545',
                    '#fd7e14',
                    '#ffc107',
                    '#17a2b8',
                    '#28a745'
                ]
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: {
                    display: false
                }
            },
            scales: {
                y: {
                    beginAtZero: true
                }
            }
        }
    });
    
    // Zoning Distribution Chart
    if (charts.zoningChart) {
        charts.zoningChart.destroy();
    }
    
    const zoningCtx = document.getElementById('zoningChart').getContext('2d');
    charts.zoningChart = new Chart(zoningCtx, {
        type: 'doughnut',
        data: {
            labels: ['RS-50', 'RS-60', 'RS-75', 'RSA', 'RM', 'Other'],
            datasets: [{
                data: calculateZoningDistribution(topLots),
                backgroundColor: [
                    '#0066cc',
                    '#28a745',
                    '#17a2b8',
                    '#ffc107',
                    '#fd7e14',
                    '#6c757d'
                ]
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: {
                    position: 'bottom'
                }
            }
        }
    });
}

function calculateScoreDistribution(lots) {
    const distribution = [0, 0, 0, 0, 0];
    lots.forEach(lot => {
        if (lot.latest_score) {
            const score = lot.latest_score.total_score;
            if (score <= 20) distribution[0]++;
            else if (score <= 40) distribution[1]++;
            else if (score <= 60) distribution[2]++;
            else if (score <= 80) distribution[3]++;
            else distribution[4]++;
        }
    });
    return distribution;
}

function calculateZoningDistribution(lots) {
    const zones = {};
    lots.forEach(lot => {
        if (lot.zoning_data && lot.zoning_data.length > 0) {
            const zone = lot.zoning_data[0].zoning_district;
            zones[zone] = (zones[zone] || 0) + 1;
        }
    });
    
    return [
        zones['RS-50'] || 0,
        zones['RS-60'] || 0,
        zones['RS-75'] || 0,
        zones['RSA'] || 0,
        zones['RM'] || 0,
        Object.keys(zones).reduce((sum, key) => {
            if (!['RS-50', 'RS-60', 'RS-75', 'RSA', 'RM'].includes(key)) {
                return sum + zones[key];
            }
            return sum;
        }, 0)
    ];
}

// Lot Analysis
async function analyzeLot(lotId) {
    try {
        showLoading(true);
        
        const response = await fetch(`${API_BASE}/lots/${lotId}`);
        if (!response.ok) throw new Error('Failed to load lot details');
        
        const lot = await response.json();
        showLotAnalysisResults(lot);
        showSection('analyze');
        
    } catch (error) {
        console.error('Error analyzing lot:', error);
        showToast('Error', 'Failed to analyze lot', 'error');
    } finally {
        showLoading(false);
    }
}

// Event Listeners
function setupEventListeners() {
    // Filter range slider
    const minScoreSlider = document.getElementById('min-score');
    const minScoreValue = document.getElementById('min-score-value');
    
    if (minScoreSlider && minScoreValue) {
        minScoreSlider.addEventListener('input', function() {
            minScoreValue.textContent = this.value;
        });
    }
    
    // Analysis forms
    const addressForm = document.getElementById('analyze-address-form');
    if (addressForm) {
        addressForm.addEventListener('submit', handleAddressAnalysis);
    }
    
    const coordinatesForm = document.getElementById('analyze-coordinates-form');
    if (coordinatesForm) {
        coordinatesForm.addEventListener('submit', handleCoordinatesAnalysis);
    }
    
    // Bungalow analysis form
    const bungalowForm = document.getElementById('bungalow-analysis-form');
    if (bungalowForm) {
        bungalowForm.addEventListener('submit', handleBungalowAnalysis);
        
        // Real-time calculations
        const inputs = bungalowForm.querySelectorAll('input');
        inputs.forEach(input => {
            input.addEventListener('input', updateBungalowQuickCalc);
        });
    }
    
    // Lender form
    const lenderForm = document.getElementById('add-lender-form');
    if (lenderForm) {
        lenderForm.addEventListener('submit', handleAddLender);
    }
}

// Form Handlers
async function handleAddressAnalysis(e) {
    e.preventDefault();
    
    const formData = {
        address: document.getElementById('address').value,
        price: parseFloat(document.getElementById('price').value),
        acres: parseFloat(document.getElementById('acres').value),
        source_url: document.getElementById('source-url').value || null
    };
    
    try {
        showLoading(true);
        
        const response = await fetch(`${API_BASE}/lots/score-address`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
            },
            body: JSON.stringify(formData)
        });
        
        if (!response.ok) {
            const error = await response.json();
            throw new Error(error.detail || 'Analysis failed');
        }
        
        const result = await response.json();
        showLotAnalysisResults(result);
        
    } catch (error) {
        console.error('Error analyzing address:', error);
        showToast('Error', error.message, 'error');
    } finally {
        showLoading(false);
    }
}

async function handleCoordinatesAnalysis(e) {
    e.preventDefault();
    
    const formData = {
        lat: parseFloat(document.getElementById('latitude').value),
        lon: parseFloat(document.getElementById('longitude').value),
        address: document.getElementById('coord-address').value || 'Coordinates-based analysis',
        price: parseFloat(document.getElementById('coord-price').value),
        acres: parseFloat(document.getElementById('coord-acres').value),
        source_url: document.getElementById('coord-source-url').value || null
    };
    
    try {
        showLoading(true);
        
        const response = await fetch(`${API_BASE}/lots/score-coordinates`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
            },
            body: JSON.stringify(formData)
        });
        
        if (!response.ok) {
            const error = await response.json();
            throw new Error(error.detail || 'Analysis failed');
        }
        
        const result = await response.json();
        showLotAnalysisResults(result);
        
    } catch (error) {
        console.error('Error analyzing coordinates:', error);
        showToast('Error', error.message, 'error');
    } finally {
        showLoading(false);
    }
}

async function handleBungalowAnalysis(e) {
    e.preventDefault();
    
    const formData = {
        address: document.getElementById('bungalow-address').value,
        purchase_price: parseFloat(document.getElementById('bungalow-price').value),
        lot_acres: parseFloat(document.getElementById('bungalow-acres').value),
        unit_count: parseInt(document.getElementById('unit-count').value),
        expected_monthly_rent: parseFloat(document.getElementById('monthly-rent').value),
        down_payment_percent: parseFloat(document.getElementById('down-payment').value),
        interest_rate: parseFloat(document.getElementById('interest-rate').value),
        loan_term_years: parseInt(document.getElementById('loan-term').value),
        construction_cost: parseFloat(document.getElementById('construction-cost').value) || 0,
        other_costs: parseFloat(document.getElementById('other-costs').value) || 0,
        owner_occupied: document.getElementById('owner-occupied').checked
    };
    
    try {
        showLoading(true);
        
        // Create query string from form data
        const queryParams = new URLSearchParams(formData);
        
        const response = await fetch(`${API_BASE}/bungalow/analyze_lot_simple?${queryParams}`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
            }
        });
        
        if (!response.ok) {
            const error = await response.json();
            throw new Error(error.detail || 'Bungalow analysis failed');
        }
        
        const result = await response.json();
        showBungalowAnalysisResults(result);
        
    } catch (error) {
        console.error('Error analyzing bungalow court:', error);
        showToast('Error', error.message, 'error');
    } finally {
        showLoading(false);
    }
}

const LENDER_TYPE_MAP = {
    BANK: 'community_bank',
    CREDIT_UNION: 'credit_union',
    MORTGAGE_BROKER: 'conventional',
    ONLINE: 'conventional',
    PORTFOLIO: 'portfolio',
};

async function handleAddLender(e) {
    e.preventDefault();

    const lenderTypeInput = document.getElementById('lender-type').value;
    const lenderType = LENDER_TYPE_MAP[lenderTypeInput] || lenderTypeInput.toLowerCase();
    const currentRate = parseFloat(document.getElementById('current-rate').value);
    const minCreditScore = document.getElementById('min-credit-score').value;

    const loanPrograms = [];
    if (document.getElementById('supports-va').checked) loanPrograms.push('va');
    if (document.getElementById('supports-conventional').checked) {
        loanPrograms.push('conventional');
    }
    if (document.getElementById('supports-usda').checked) loanPrograms.push('usda');

    const formData = {
        name: document.getElementById('lender-name').value.trim(),
        lender_type: lenderType,
        va_approved: document.getElementById('supports-va').checked,
        contact_info: {
            email: document.getElementById('contact-email').value.trim() || undefined,
            phone: document.getElementById('contact-phone').value.trim() || undefined,
            website: document.getElementById('website-url').value.trim() || undefined,
        },
        loan_programs: loanPrograms,
        notes: document.getElementById('lender-notes').value.trim() || null,
    };

    if (!Number.isNaN(currentRate)) {
        formData.interest_rate_range_low = currentRate;
        formData.interest_rate_range_high = currentRate;
    }

    if (minCreditScore) {
        formData.requirements = { min_credit_score: parseInt(minCreditScore, 10) };
    }

    try {
        showLoading(true);

        const response = await fetch(`${API_BASE}/bungalow/lenders`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
            },
            body: JSON.stringify(formData),
        });

        if (!response.ok) {
            const error = await response.json();
            throw new Error(error.detail || 'Failed to add lender');
        }

        const lender = await response.json();
        showToast('Success', `Added lender: ${lender.name}`, 'success');

        const modal = bootstrap.Modal.getInstance(document.getElementById('addLenderModal'));
        if (modal) modal.hide();

        document.getElementById('add-lender-form').reset();
        await loadLenders();
    } catch (error) {
        console.error('Error adding lender:', error);
        showToast('Error', error.message, 'error');
    } finally {
        showLoading(false);
    }
}

function updateBungalowQuickCalc() {
    const price = parseFloat(document.getElementById('bungalow-price')?.value) || 0;
    const constructionCost = parseFloat(document.getElementById('construction-cost')?.value) || 0;
    const otherCosts = parseFloat(document.getElementById('other-costs')?.value) || 0;
    const unitCount = parseInt(document.getElementById('unit-count')?.value) || 6;
    const monthlyRent = parseFloat(document.getElementById('monthly-rent')?.value) || 0;
    const downPayment = parseFloat(document.getElementById('down-payment')?.value) || 10;
    const interestRate = parseFloat(document.getElementById('interest-rate')?.value) || 6.5;
    const loanTerm = parseInt(document.getElementById('loan-term')?.value) || 30;
    
    // Calculate total investment
    const totalInvestment = price + constructionCost + otherCosts;
    const downPaymentAmount = totalInvestment * (downPayment / 100);
    const loanAmount = totalInvestment - downPaymentAmount;
    
    // Calculate monthly payment (simplified)
    const monthlyRate = (interestRate / 100) / 12;
    const numPayments = loanTerm * 12;
    const monthlyPayment = loanAmount * (monthlyRate * Math.pow(1 + monthlyRate, numPayments)) / 
                          (Math.pow(1 + monthlyRate, numPayments) - 1);
    
    // Calculate cash flow
    const grossRent = monthlyRent * unitCount;
    const netRent = grossRent * 0.75; // Assume 25% for vacancy/expenses
    const cashFlow = netRent - monthlyPayment;
    
    // Update display
    document.getElementById('total-investment').textContent = `$${totalInvestment.toLocaleString()}`;
    document.getElementById('gross-rent').textContent = `$${grossRent.toLocaleString()}`;
    document.getElementById('monthly-payment').textContent = `$${monthlyPayment.toLocaleString()}`;
    
    const cashFlowElement = document.getElementById('cash-flow');
    cashFlowElement.textContent = `$${Math.round(cashFlow).toLocaleString()}`;
    cashFlowElement.className = cashFlow > 0 ? 'h5 text-success' : 'h5 text-danger';
}

// Analysis Results Display
function showLotAnalysisResults(lot) {
    const resultsContainer = document.getElementById('analysis-results');
    const resultsBody = document.getElementById('analysis-results-body');
    
    if (!lot.latest_score) {
        resultsBody.innerHTML = '<div class="alert alert-warning">No scoring data available for this lot.</div>';
        resultsContainer.style.display = 'block';
        return;
    }
    
    const score = lot.latest_score;
    const scoreClass = getScoreClass(score.total_score);
    
    resultsBody.innerHTML = `
        <div class="row">
            <div class="col-lg-8">
                <div class="analysis-section">
                    <h5><i class="fas fa-chart-bar"></i> Overall Score</h5>
                    <div class="row">
                        <div class="col-md-3">
                            <div class="metric-card">
                                <div class="metric-value score-badge ${scoreClass}">${score.total_score.toFixed(1)}</div>
                                <div class="metric-label">Total Score</div>
                            </div>
                        </div>
                        <div class="col-md-3">
                            <div class="metric-card">
                                <div class="metric-value text-primary">${score.zoning_score || 0}</div>
                                <div class="metric-label">Zoning Score</div>
                            </div>
                        </div>
                        <div class="col-md-3">
                            <div class="metric-card">
                                <div class="metric-value text-success">${score.price_score || 0}</div>
                                <div class="metric-label">Price Score</div>
                            </div>
                        </div>
                        <div class="col-md-3">
                            <div class="metric-card">
                                <div class="metric-value text-info">${score.size_score || 0}</div>
                                <div class="metric-label">Size Score</div>
                            </div>
                        </div>
                    </div>
                </div>
                
                <div class="analysis-section">
                    <h5><i class="fas fa-check-circle"></i> Eligibility Status</h5>
                    <div class="row">
                        <div class="col-md-6">
                            <div class="alert ${score.va_loan_eligible ? 'alert-success' : 'alert-warning'}">
                                <strong>VA Loan Eligible:</strong> 
                                ${score.va_loan_eligible ? 
                                    '<i class="fas fa-check"></i> Yes' : 
                                    '<i class="fas fa-times"></i> No'
                                }
                            </div>
                        </div>
                        <div class="col-md-6">
                            <div class="alert ${score.tiny_house_eligible ? 'alert-success' : 'alert-warning'}">
                                <strong>Tiny House Eligible:</strong> 
                                ${score.tiny_house_eligible ? 
                                    '<i class="fas fa-check"></i> Yes' : 
                                    '<i class="fas fa-times"></i> No'
                                }
                            </div>
                        </div>
                    </div>
                </div>
                
                <div class="analysis-section">
                    <h5><i class="fas fa-list-check"></i> Check Results</h5>
                    <div class="row">
                        <div class="col-md-6">
                            <h6 class="text-success">Passed Checks</h6>
                            <ul class="list-group list-group-flush">
                                ${(score.passed_checks || []).map(check => 
                                    `<li class="list-group-item"><i class="fas fa-check text-success"></i> ${check}</li>`
                                ).join('')}
                            </ul>
                        </div>
                        <div class="col-md-6">
                            <h6 class="text-danger">Failed Checks</h6>
                            <ul class="list-group list-group-flush">
                                ${(score.failed_checks || []).map(check => 
                                    `<li class="list-group-item"><i class="fas fa-times text-danger"></i> ${check}</li>`
                                ).join('')}
                            </ul>
                        </div>
                    </div>
                </div>
                
                ${score.warnings && score.warnings.length > 0 ? `
                    <div class="analysis-section">
                        <h5><i class="fas fa-exclamation-triangle"></i> Warnings</h5>
                        <ul class="list-group">
                            ${score.warnings.map(warning => 
                                `<li class="list-group-item list-group-item-warning">
                                    <i class="fas fa-exclamation-triangle"></i> ${warning}
                                </li>`
                            ).join('')}
                        </ul>
                    </div>
                ` : ''}
            </div>
            
            <div class="col-lg-4">
                <div class="card">
                    <div class="card-header">
                        <h5><i class="fas fa-info-circle"></i> Property Details</h5>
                    </div>
                    <div class="card-body">
                        <table class="table table-sm">
                            <tr>
                                <td><strong>Address:</strong></td>
                                <td>${lot.address || 'Unknown'}</td>
                            </tr>
                            <tr>
                                <td><strong>Price:</strong></td>
                                <td>$${lot.price?.toLocaleString() || 'N/A'}</td>
                            </tr>
                            <tr>
                                <td><strong>Size:</strong></td>
                                <td>${lot.acres} acres</td>
                            </tr>
                            <tr>
                                <td><strong>Zoning:</strong></td>
                                <td>${lot.zoning_data?.[0]?.zoning_district || 'Unknown'}</td>
                            </tr>
                            ${lot.zoning_data?.[0]?.lot_area_sqft ? `
                                <tr>
                                    <td><strong>Lot Area:</strong></td>
                                    <td>${lot.zoning_data[0].lot_area_sqft.toLocaleString()} sqft</td>
                                </tr>
                            ` : ''}
                        </table>
                    </div>
                </div>
                
                ${score.estimated_total_cost || score.estimated_build_cost ? `
                    <div class="card mt-3">
                        <div class="card-header">
                            <h5><i class="fas fa-dollar-sign"></i> Cost Estimates</h5>
                        </div>
                        <div class="card-body">
                            ${score.estimated_total_cost ? `
                                <div class="mb-3">
                                    <strong>Total Project Cost:</strong><br>
                                    <span class="h5 text-primary">$${score.estimated_total_cost.toLocaleString()}</span>
                                </div>
                            ` : ''}
                            ${score.estimated_build_cost ? `
                                <div class="mb-3">
                                    <strong>Build Cost:</strong><br>
                                    <span class="h5 text-success">$${score.estimated_build_cost.toLocaleString()}</span>
                                </div>
                            ` : ''}
                        </div>
                    </div>
                ` : ''}
                
                <div class="card mt-3">
                    <div class="card-header">
                        <h5><i class="fas fa-tools"></i> Actions</h5>
                    </div>
                    <div class="card-body">
                        <div class="d-grid gap-2">
                            <button class="btn btn-warning btn-lg" onclick="viewFinancialPackage(${lot.id})">
                                <i class="fas fa-file-invoice-dollar"></i> Financial Package
                            </button>
                            <button class="btn btn-primary" onclick="findMatchingLenders(${lot.id})">
                                <i class="fas fa-university"></i> Find Lenders
                            </button>
                            <button class="btn btn-success" onclick="analyzeBungalowPotential(${lot.id})">
                                <i class="fas fa-building"></i> Bungalow Analysis
                            </button>
                            <button class="btn btn-outline-secondary" onclick="exportAnalysis(${lot.id})">
                                <i class="fas fa-download"></i> Export Report
                            </button>
                        </div>
                    </div>
                </div>
            </div>
        </div>
    `;
    
    resultsContainer.style.display = 'block';
    resultsContainer.scrollIntoView({ behavior: 'smooth' });
}

function showBungalowAnalysisResults(analysis) {
    const resultsContainer = document.getElementById('bungalow-results');
    const resultsBody = document.getElementById('bungalow-results-body');
    
    const summary = analysis.analysis_summary;
    const financial = analysis.financial_details;
    const development = analysis.development_details;
    const compliance = analysis.compliance;
    
    resultsBody.innerHTML = `
        <div class="row">
            <div class="col-lg-8">
                <div class="analysis-section">
                    <h5><i class="fas fa-home"></i> Development Summary</h5>
                    <div class="row">
                        <div class="col-md-3">
                            <div class="metric-card">
                                <div class="metric-value text-primary">$${summary.total_investment.toLocaleString()}</div>
                                <div class="metric-label">Total Investment</div>
                            </div>
                        </div>
                        <div class="col-md-3">
                            <div class="metric-card">
                                <div class="metric-value ${summary.monthly_cash_flow > 0 ? 'text-success' : 'text-danger'}">
                                    $${Math.round(summary.monthly_cash_flow).toLocaleString()}
                                </div>
                                <div class="metric-label">Monthly Cash Flow</div>
                            </div>
                        </div>
                        <div class="col-md-3">
                            <div class="metric-card">
                                <div class="metric-value text-info">${summary.dscr.toFixed(2)}</div>
                                <div class="metric-label">DSCR</div>
                            </div>
                        </div>
                        <div class="col-md-3">
                            <div class="metric-card">
                                <div class="metric-value text-warning">${summary.cash_on_cash_return.toFixed(1)}%</div>
                                <div class="metric-label">Cash on Cash Return</div>
                            </div>
                        </div>
                    </div>
                </div>
                
                <div class="analysis-section">
                    <h5><i class="fas fa-dollar-sign"></i> Financial Breakdown</h5>
                    <div class="row">
                        <div class="col-md-6">
                            <table class="table table-sm">
                                <tr><td><strong>Purchase Price:</strong></td><td>$${financial.purchase_price.toLocaleString()}</td></tr>
                                <tr><td><strong>Construction Cost:</strong></td><td>$${financial.construction_cost.toLocaleString()}</td></tr>
                                <tr><td><strong>Other Costs:</strong></td><td>$${financial.other_costs.toLocaleString()}</td></tr>
                                <tr><td><strong>Down Payment:</strong></td><td>$${financial.down_payment.toLocaleString()}</td></tr>
                                <tr><td><strong>Loan Amount:</strong></td><td>$${financial.loan_amount.toLocaleString()}</td></tr>
                            </table>
                        </div>
                        <div class="col-md-6">
                            <table class="table table-sm">
                                <tr><td><strong>Monthly Payment:</strong></td><td>$${Math.round(financial.monthly_payment).toLocaleString()}</td></tr>
                                <tr><td><strong>Gross Monthly Rent:</strong></td><td>$${financial.gross_monthly_rent.toLocaleString()}</td></tr>
                                <tr><td><strong>Net Monthly Rent:</strong></td><td>$${Math.round(financial.net_monthly_rent).toLocaleString()}</td></tr>
                                <tr><td><strong>Annual NOI:</strong></td><td>$${financial.annual_noi.toLocaleString()}</td></tr>
                            </table>
                        </div>
                    </div>
                </div>
                
                <div class="analysis-section">
                    <h5><i class="fas fa-building"></i> Development Details</h5>
                    <div class="row">
                        <div class="col-md-6">
                            <ul class="list-group list-group-flush">
                                <li class="list-group-item d-flex justify-content-between">
                                    <span>Number of Units:</span>
                                    <strong>${development.unit_count}</strong>
                                </li>
                                <li class="list-group-item d-flex justify-content-between">
                                    <span>Expected Rent per Unit:</span>
                                    <strong>$${development.expected_monthly_rent.toLocaleString()}</strong>
                                </li>
                                <li class="list-group-item d-flex justify-content-between">
                                    <span>Lot Size:</span>
                                    <strong>${development.lot_acres} acres</strong>
                                </li>
                            </ul>
                        </div>
                        <div class="col-md-6">
                            <div class="alert ${compliance.va_eligible ? 'alert-success' : 'alert-warning'}">
                                <strong>VA Loan Eligible:</strong> 
                                ${compliance.va_eligible ? 
                                    '<i class="fas fa-check"></i> Yes' : 
                                    '<i class="fas fa-times"></i> No'
                                }
                            </div>
                            
                            <div class="alert ${compliance.zoning_compliant ? 'alert-success' : 'alert-warning'}">
                                <strong>Basic Zoning Compliant:</strong> 
                                ${compliance.zoning_compliant ? 
                                    '<i class="fas fa-check"></i> Likely' : 
                                    '<i class="fas fa-exclamation-triangle"></i> May Need Variance'
                                }
                            </div>
                        </div>
                    </div>
                </div>
                
                <div class="analysis-section">
                    <h5><i class="fas fa-info-circle"></i> Important Notes</h5>
                    <ul class="list-group">
                        ${compliance.notes.map(note => 
                            `<li class="list-group-item"><i class="fas fa-exclamation-circle text-warning"></i> ${note}</li>`
                        ).join('')}
                    </ul>
                </div>
            </div>
            
            <div class="col-lg-4">
                <div class="card">
                    <div class="card-header">
                        <h5><i class="fas fa-chart-pie"></i> Investment Summary</h5>
                    </div>
                    <div class="card-body">
                        <canvas id="investmentChart" height="200"></canvas>
                    </div>
                </div>
                
                <div class="card mt-3">
                    <div class="card-header">
                        <h5><i class="fas fa-tools"></i> Next Steps</h5>
                    </div>
                    <div class="card-body">
                        <div class="d-grid gap-2">
                            <button class="btn btn-primary" onclick="findBungalowLenders()">
                                <i class="fas fa-university"></i> Find Specialized Lenders
                            </button>
                            <button class="btn btn-success" onclick="downloadAnalysisReport()">
                                <i class="fas fa-download"></i> Download Report
                            </button>
                            <button class="btn btn-outline-secondary" onclick="scheduleConsultation()">
                                <i class="fas fa-calendar"></i> Schedule Consultation
                            </button>
                        </div>
                    </div>
                </div>
                
                <div class="card mt-3">
                    <div class="card-header">
                        <h5><i class="fas fa-lightbulb"></i> Recommendations</h5>
                    </div>
                    <div class="card-body">
                        <ul class="list-unstyled">
                            <li><i class="fas fa-check-circle text-success"></i> Verify zoning with city planning</li>
                            <li><i class="fas fa-check-circle text-success"></i> Get professional property appraisal</li>
                            <li><i class="fas fa-check-circle text-success"></i> Research local rental market</li>
                            <li><i class="fas fa-check-circle text-success"></i> Consult with construction experts</li>
                            <li><i class="fas fa-check-circle text-success"></i> Review financing options</li>
                        </ul>
                    </div>
                </div>
            </div>
        </div>
    `;
    
    resultsContainer.style.display = 'block';
    resultsContainer.scrollIntoView({ behavior: 'smooth' });
    
    // Create investment breakdown chart
    setTimeout(() => {
        createInvestmentChart(financial);
    }, 100);
}

function createInvestmentChart(financial) {
    const ctx = document.getElementById('investmentChart');
    if (!ctx) return;
    
    new Chart(ctx, {
        type: 'doughnut',
        data: {
            labels: ['Purchase Price', 'Construction', 'Other Costs'],
            datasets: [{
                data: [
                    financial.purchase_price,
                    financial.construction_cost,
                    financial.other_costs
                ],
                backgroundColor: [
                    '#0066cc',
                    '#28a745', 
                    '#ffc107'
                ]
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: {
                    position: 'bottom'
                }
            }
        }
    });
}

// Lender Management
async function loadLenders() {
    try {
        const response = await fetch(`${API_BASE}/bungalow/lenders_simple`);
        if (!response.ok) throw new Error('Failed to load lenders');
        
        const lenders = await response.json();
        displayLenders(lenders);
        
    } catch (error) {
        console.error('Error loading lenders:', error);
        document.getElementById('lender-results').innerHTML = `
            <div class="alert alert-warning">
                <i class="fas fa-exclamation-triangle"></i>
                Failed to load lenders. Please check your connection and try again.
            </div>
        `;
    }
}

function displayLenders(lenders) {
    const container = document.getElementById('lender-results');
    
    if (!lenders || lenders.length === 0) {
        container.innerHTML = `
            <div class="alert alert-info">
                <i class="fas fa-info-circle"></i>
                No lenders found. Click "Add Lender" to populate the database.
            </div>
        `;
        return;
    }
    
    container.innerHTML = lenders.map(lender => `
        <div class="lender-card">
            <div class="d-flex justify-content-between align-items-start">
                <div class="flex-grow-1">
                    <div class="lender-name">${lender.name}</div>
                    <span class="lender-type">${lender.lender_type}</span>
                    
                    <div class="mt-2">
                        <div class="row">
                            <div class="col-md-6">
                                <small><strong>Interest Rate:</strong> ${lender.current_interest_rate || 'N/A'}%</small>
                            </div>
                            <div class="col-md-6">
                                <small><strong>Min Credit Score:</strong> ${lender.min_credit_score || 'N/A'}</small>
                            </div>
                        </div>
                    </div>
                    
                    <div class="mt-2">
                        ${lender.supports_va_loans ? '<span class="specialty-badge va-loan">VA Loans</span>' : ''}
                        ${lender.supports_conventional ? '<span class="specialty-badge">Conventional</span>' : ''}
                        ${lender.supports_usda ? '<span class="specialty-badge">USDA</span>' : ''}
                        ${lender.specializes_tiny_house ? '<span class="specialty-badge tiny-house">Tiny House</span>' : ''}
                        ${lender.specializes_multi_unit ? '<span class="specialty-badge multi-unit">Multi-Unit</span>' : ''}
                    </div>
                    
                    ${lender.notes ? `<div class="mt-2"><small class="text-muted">${lender.notes}</small></div>` : ''}
                </div>
                
                <div class="text-end">
                    <div class="lender-rating mb-2">
                        ${'★'.repeat(Math.floor(lender.rating || 0))}${'☆'.repeat(5 - Math.floor(lender.rating || 0))}
                    </div>
                    <div class="btn-group-vertical btn-group-sm">
                        <button class="btn btn-outline-primary" onclick="contactLender(${lender.id})">
                            <i class="fas fa-phone"></i> Contact
                        </button>
                        <button class="btn btn-outline-secondary" onclick="viewLenderDetails(${lender.id})">
                            <i class="fas fa-eye"></i> Details
                        </button>
                    </div>
                </div>
            </div>
        </div>
    `).join('');
}

async function searchLenders() {
    const loanType = document.getElementById('loan-type').value;
    const specialty = document.getElementById('specialty-filter').value;
    const maxRate = document.getElementById('max-rate').value;
    
    let url = `${API_BASE}/lenders/`;
    const params = new URLSearchParams();
    
    if (loanType) params.append('loan_type', loanType);
    if (specialty) params.append('specialty', specialty);
    if (maxRate) params.append('max_rate', maxRate);
    
    if (params.toString()) {
        url += '?' + params.toString();
    }
    
    try {
        const response = await fetch(url);
        if (!response.ok) throw new Error('Search failed');
        
        const lenders = await response.json();
        displayLenders(lenders);
        
    } catch (error) {
        console.error('Error searching lenders:', error);
        showToast('Error', 'Failed to search lenders', 'error');
    }
}

// Utility Functions
function getScoreColor(score) {
    if (score >= 80) return 'excellent';
    if (score >= 60) return 'good';
    if (score >= 40) return 'fair';
    return 'poor';
}

function getScoreClass(score) {
    if (score >= 80) return 'score-excellent';
    if (score >= 60) return 'score-good';
    if (score >= 40) return 'score-fair';
    return 'score-poor';
}

function showLoading(show) {
    const overlay = document.getElementById('loading-overlay');
    overlay.style.display = show ? 'flex' : 'none';
}

function showToast(title, message, type = 'info') {
    const container = document.getElementById('toast-container');
    const toastId = 'toast_' + Date.now();
    
    const iconClass = {
        'success': 'fas fa-check-circle',
        'error': 'fas fa-exclamation-circle',
        'warning': 'fas fa-exclamation-triangle',
        'info': 'fas fa-info-circle'
    }[type] || 'fas fa-info-circle';
    
    const bgClass = {
        'success': 'bg-success',
        'error': 'bg-danger',
        'warning': 'bg-warning',
        'info': 'bg-info'
    }[type] || 'bg-info';
    
    const toast = document.createElement('div');
    toast.id = toastId;
    toast.className = 'toast';
    toast.setAttribute('role', 'alert');
    toast.innerHTML = `
        <div class="toast-header ${bgClass} text-white">
            <i class="${iconClass} me-2"></i>
            <strong class="me-auto">${title}</strong>
            <button type="button" class="btn-close btn-close-white" data-bs-dismiss="toast"></button>
        </div>
        <div class="toast-body">
            ${message}
        </div>
    `;
    
    container.appendChild(toast);
    
    const bsToast = new bootstrap.Toast(toast);
    bsToast.show();
    
    // Remove toast element after it's hidden
    toast.addEventListener('hidden.bs.toast', function() {
        container.removeChild(toast);
    });
}

// Admin Functions
async function loadScrapingPlatforms() {
    const select = document.getElementById('scrape-platforms');
    if (!select) return;

    try {
        const response = await fetch(`${API_BASE}/scraping/platforms`);
        if (!response.ok) return;
        const data = await response.json();
        while (select.firstChild) {
            select.removeChild(select.firstChild);
        }

        const allOption = document.createElement('option');
        allOption.value = 'all';
        allOption.textContent = 'All listing platforms';
        select.appendChild(allOption);

        (data.listing || []).forEach(platform => {
            const option = document.createElement('option');
            option.value = platform.key;
            let label = platform.name;
            if (platform.rate_limited) label += ' (rate-limited)';
            if (platform.requires_api_key) label += ' (API key)';
            option.textContent = label;
            select.appendChild(option);
        });
    } catch (error) {
        console.error('Error loading scraping platforms:', error);
    }
}

async function triggerScrapingJob() {
    try {
        showLoading(true);

        const platformSelect = document.getElementById('scrape-platforms');
        const maxPagesInput = document.getElementById('scrape-max-pages');
        const selectedPlatforms = platformSelect
            ? Array.from(platformSelect.selectedOptions).map(o => o.value)
            : [];
        const maxPages = maxPagesInput ? parseInt(maxPagesInput.value, 10) || 1 : 1;

        const payload = {
            max_pages: maxPages,
            platforms: selectedPlatforms.length ? selectedPlatforms : null
        };
        
        const response = await fetch(`${API_BASE}/scraping/run`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
            },
            body: JSON.stringify(payload)
        });
        
        if (!response.ok) throw new Error('Failed to start scraping job');
        
        const result = await response.json();
        showToast('Success', 'Scraping job started. This may take a minute...', 'success');

        // Background job runs asynchronously; refresh after a short delay
        await new Promise(resolve => setTimeout(resolve, 5000));
        await loadDashboardData();
        if (document.getElementById('lots')?.classList.contains('active')) {
            await loadLots();
        }
        showToast('Info', 'Scraping job finished. Dashboard and lot data refreshed.', 'info');
        
    } catch (error) {
        console.error('Error starting scraping job:', error);
        showToast('Error', 'Failed to start scraping job', 'error');
    } finally {
        showLoading(false);
    }
}

async function testEmailNotification() {
    try {
        const response = await fetch(`${API_BASE}/notifications/test`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
            },
            body: JSON.stringify({
                email_type: 'weekly_summary'
            })
        });
        
        if (!response.ok) throw new Error('Failed to send test email');
        
        showToast('Success', 'Test email queued for sending', 'success');
        
    } catch (error) {
        console.error('Error sending test email:', error);
        showToast('Error', 'Failed to send test email', 'error');
    }
}

async function checkSystemHealth() {
    try {
        const response = await fetch(`${API_BASE}/health/detailed`);
        const health = await response.json();
        
        updateSystemHealthDisplay(health);
        updateSystemStatusInNav(health.status);
        
    } catch (error) {
        console.error('Error checking system health:', error);
        updateSystemStatusInNav('unhealthy');
    }
}

function updateSystemHealthDisplay(health) {
    const container = document.getElementById('system-health');
    
    container.innerHTML = `
        <div class="row">
            <div class="col-md-6">
                <div class="health-item">
                    <div>
                        <strong>Overall Status</strong><br>
                        <small>System-wide health check</small>
                    </div>
                    <span class="health-status ${health.status}">${health.status.toUpperCase()}</span>
                </div>
                
                <div class="health-item">
                    <div>
                        <strong>Database</strong><br>
                        <small>Data storage and retrieval</small>
                    </div>
                    <span class="health-status ${health.services?.database?.status || 'unknown'}">
                        ${(health.services?.database?.status || 'unknown').toUpperCase()}
                    </span>
                </div>
                
                <div class="health-item">
                    <div>
                        <strong>ArcGIS Service</strong><br>
                        <small>Zoning data integration</small>
                    </div>
                    <span class="health-status ${health.services?.arcgis?.status || 'unknown'}">
                        ${(health.services?.arcgis?.status || 'unknown').toUpperCase()}
                    </span>
                </div>
            </div>
            
            <div class="col-md-6">
                <div class="health-item">
                    <div>
                        <strong>Email Service</strong><br>
                        <small>Notification system</small>
                    </div>
                    <span class="health-status ${health.services?.email?.status || 'unknown'}">
                        ${(health.services?.email?.status || 'unknown').toUpperCase()}
                    </span>
                </div>
                
                <div class="health-item">
                    <div>
                        <strong>Job Scheduler</strong><br>
                        <small>Background tasks</small>
                    </div>
                    <span class="health-status ${health.services?.scheduler?.status === 'running' ? 'healthy' : 'unhealthy'}">
                        ${health.services?.scheduler?.status?.toUpperCase() || 'UNKNOWN'}
                    </span>
                </div>
                
                <div class="health-item">
                    <div>
                        <strong>Last Updated</strong><br>
                        <small>${new Date().toLocaleString()}</small>
                    </div>
                    <button class="btn btn-sm btn-outline-primary" onclick="checkSystemHealth()">
                        <i class="fas fa-refresh"></i> Refresh
                    </button>
                </div>
            </div>
        </div>
    `;
}

function updateSystemStatusInNav(status) {
    const statusElement = document.getElementById('system-status');
    if (!statusElement) return;
    
    const iconClass = {
        'healthy': 'fas fa-circle text-success',
        'degraded': 'fas fa-exclamation-triangle text-warning', 
        'unhealthy': 'fas fa-circle text-danger'
    }[status] || 'fas fa-circle text-secondary';
    
    const statusText = {
        'healthy': 'System Online',
        'degraded': 'System Degraded',
        'unhealthy': 'System Offline'
    }[status] || 'System Unknown';
    
    statusElement.innerHTML = `<i class="${iconClass}"></i> ${statusText}`;
}

function refreshDashboard() {
    loadDashboardData();
    showToast('Info', 'Dashboard data refreshed', 'info');
}

function getCurrentLocation() {
    if (navigator.geolocation) {
        navigator.geolocation.getCurrentPosition(
            function(position) {
                document.getElementById('latitude').value = position.coords.latitude.toFixed(5);
                document.getElementById('longitude').value = position.coords.longitude.toFixed(5);
                showToast('Success', 'Location coordinates filled', 'success');
            },
            function(error) {
                showToast('Error', 'Failed to get current location: ' + error.message, 'error');
            }
        );
    } else {
        showToast('Error', 'Geolocation is not supported by this browser', 'error');
    }
}

function applyFilters() {
    loadLots();
}

function viewLotDetails(lotId) {
    analyzeLot(lotId);
}

function selectLot(lot) {
    document.querySelectorAll('.lot-result-card').forEach(card => {
        card.classList.toggle('selected', card.dataset.lotId === String(lot.id));
    });

    if (lot.lat && lot.lon && map) {
        map.setView([lot.lat, lot.lon], 15);
    }
}

function findMatchingLenders(lotId) {
    showSection('lenders');
    showToast('Info', 'Finding matching lenders...', 'info');
}

function analyzeBungalowPotential(lotId) {
    showSection('bungalow');
    showToast('Info', 'Switching to bungalow court analysis...', 'info');
}

function exportAnalysis(lotId) {
    showToast('Info', 'Analysis export feature coming soon', 'info');
}

function contactLender(lenderId) {
    showToast('Info', 'Lender contact feature coming soon', 'info');
}

function viewLenderDetails(lenderId) {
    showToast('Info', 'Lender details feature coming soon', 'info');
}

function saveLender() {
    const form = document.getElementById('add-lender-form');
    if (form) {
        form.requestSubmit();
    }
}

function exportData() {
    showToast('Info', 'Data export feature coming soon', 'info');
}

function cleanupOldData() {
    showToast('Info', 'Data cleanup feature coming soon', 'info');
}

function showDatabaseStats() {
    showToast('Info', 'Database statistics feature coming soon', 'info');
}

function confirmAction(action) {
    if (confirm(`Are you sure you want to ${action}? This action cannot be undone.`)) {
        showToast('Warning', `${action} feature coming soon`, 'warning');
    }
}

// Bungalow-specific functions
function findBungalowLenders() {
    showSection('lenders');
    showToast('Info', 'Finding specialized bungalow court lenders...', 'info');
}

function downloadAnalysisReport() {
    showToast('Info', 'Analysis report download feature coming soon', 'info');
}

function scheduleConsultation() {
    showToast('Info', 'Consultation scheduling feature coming soon', 'info');
}

// Financial Package Display
async function viewFinancialPackage(lotId) {
    try {
        showLoading(true);
        const response = await fetch(`${API_BASE}/project/financial-analysis/lot/${lotId}?rent_per_unit=1950`);
        if (!response.ok) throw new Error('Failed to load financial package');
        const data = await response.json();

        const lot = data.lot_details || {};
        const inv = data.investment_breakdown;
        const mo = data.monthly_expense_breakdown;
        const inc = data.monthly_income_breakdown;
        const prof = data.profitability_analysis;
        const risk = data.risk_mitigation_for_lender;
        const fiveYr = data.five_year_projection || [];
        const subs = data.additional_income_and_savings;

        const resultsBody = document.getElementById('analysis-results-body');
        const resultsContainer = document.getElementById('analysis-results');

        resultsBody.innerHTML = `
            <div class="mb-4">
                <h4 class="text-primary"><i class="fas fa-file-invoice-dollar"></i> Lender Financial Package</h4>
                <p class="text-muted">${lot.address || 'Project Analysis'} — ${lot.zoning_district || ''} — Score: ${lot.lot_score || 'N/A'}</p>
            </div>

            <div class="row">
                <div class="col-lg-6">
                    <div class="card mb-3">
                        <div class="card-header bg-primary text-white"><h5 class="mb-0"><i class="fas fa-coins"></i> Investment Breakdown</h5></div>
                        <div class="card-body">
                            <table class="table table-sm">
                                <tr><td>Land Acquisition</td><td class="text-end">$${inv.land_acquisition.toLocaleString()}</td></tr>
                                <tr><td>Construction (${inv.construction.prefab_tiny_homes.units} units)</td><td class="text-end">$${inv.construction.construction_subtotal.toLocaleString()}</td></tr>
                                <tr><td>Power Center (Solar/Battery/Wind)</td><td class="text-end">$${inv.power_center.power_center_subtotal.toLocaleString()}</td></tr>
                                <tr><td>Site Prep</td><td class="text-end">$${inv.other_costs.site_preparation.toLocaleString()}</td></tr>
                                <tr><td>Permits</td><td class="text-end">$${inv.other_costs.permits_and_fees.toLocaleString()}</td></tr>
                                <tr><td>Contingency (10%)</td><td class="text-end">$${inv.other_costs.contingency_10_pct.toLocaleString()}</td></tr>
                                <tr class="table-secondary"><td><strong>Gross Total</strong></td><td class="text-end"><strong>$${inv.gross_project_cost.toLocaleString()}</strong></td></tr>
                                <tr class="text-success"><td>HOMES Rebate</td><td class="text-end">${inv.grants_and_rebates_applied.federal_homes_rebate.total.toLocaleString()}</td></tr>
                                <tr class="text-success"><td>HEAR Rebate</td><td class="text-end">${inv.grants_and_rebates_applied.federal_hear_rebate.total.toLocaleString()}</td></tr>
                                <tr class="table-primary"><td><strong>Net Project Cost</strong></td><td class="text-end"><strong>$${inv.net_project_cost_after_rebates.toLocaleString()}</strong></td></tr>
                                <tr><td>VA Loan ($0 down)</td><td class="text-end">$${inv.va_loan_amount.toLocaleString()}</td></tr>
                            </table>
                        </div>
                    </div>
                </div>

                <div class="col-lg-6">
                    <div class="card mb-3">
                        <div class="card-header bg-danger text-white"><h5 class="mb-0"><i class="fas fa-arrow-down"></i> Monthly Expenses</h5></div>
                        <div class="card-body">
                            <table class="table table-sm">
                                <tr><td>Mortgage (P&I)</td><td class="text-end">$${mo.mortgage_principal_and_interest.monthly.toLocaleString()}</td></tr>
                                <tr><td>Property Tax</td><td class="text-end">$${mo.property_tax.monthly.toLocaleString()}</td></tr>
                                <tr><td>Insurance</td><td class="text-end">$${mo.insurance.monthly.toLocaleString()}</td></tr>
                                <tr><td>Maintenance Reserve</td><td class="text-end">$${mo.maintenance_reserve.monthly.toLocaleString()}</td></tr>
                                <tr><td>Utilities (solar-powered)</td><td class="text-end">$${mo.utilities.monthly}</td></tr>
                                <tr class="table-danger"><td><strong>Total Expenses</strong></td><td class="text-end"><strong>$${mo.total_monthly_expenses.toLocaleString()}/mo</strong></td></tr>
                            </table>
                        </div>
                    </div>

                    <div class="card mb-3">
                        <div class="card-header bg-success text-white"><h5 class="mb-0"><i class="fas fa-arrow-up"></i> Monthly Income (HUD-VASH)</h5></div>
                        <div class="card-body">
                            <table class="table table-sm">
                                <tr><td>Rent (${inc.gross_rental_income.rental_units} units × $${inc.gross_rental_income.per_unit.toLocaleString()})</td><td class="text-end">$${inc.gross_rental_income.monthly.toLocaleString()}</td></tr>
                                <tr><td>Vacancy Loss (${inc.vacancy_loss.rate_pct}% — govt guaranteed)</td><td class="text-end text-danger">-$${inc.vacancy_loss.monthly.toLocaleString()}</td></tr>
                                <tr class="table-success"><td><strong>Effective Income</strong></td><td class="text-end"><strong>$${inc.effective_gross_income.monthly.toLocaleString()}/mo</strong></td></tr>
                            </table>
                        </div>
                    </div>
                </div>
            </div>

            <div class="row">
                <div class="col-lg-4">
                    <div class="card mb-3 ${prof.net_cash_flow_after_debt_service.monthly >= 0 ? 'border-success' : 'border-warning'}">
                        <div class="card-body text-center">
                            <h6 class="text-muted">Net Cash Flow</h6>
                            <h3 class="${prof.net_cash_flow_after_debt_service.monthly >= 0 ? 'text-success' : 'text-warning'}">
                                $${prof.net_cash_flow_after_debt_service.monthly.toLocaleString()}/mo
                            </h3>
                            <small>$${prof.net_cash_flow_after_debt_service.annual.toLocaleString()}/yr</small>
                        </div>
                    </div>
                </div>
                <div class="col-lg-4">
                    <div class="card mb-3 ${prof.debt_service_coverage_ratio.meets_lender_requirement ? 'border-success' : 'border-danger'}">
                        <div class="card-body text-center">
                            <h6 class="text-muted">DSCR</h6>
                            <h3 class="${prof.debt_service_coverage_ratio.meets_lender_requirement ? 'text-success' : 'text-danger'}">
                                ${prof.debt_service_coverage_ratio.dscr}x
                            </h3>
                            <small>${prof.debt_service_coverage_ratio.meets_lender_requirement ? '✅ Meets 1.25x requirement' : '⚠️ Below 1.25x requirement'}</small>
                        </div>
                    </div>
                </div>
                <div class="col-lg-4">
                    <div class="card mb-3 border-info">
                        <div class="card-body text-center">
                            <h6 class="text-muted">Cap Rate</h6>
                            <h3 class="text-info">${prof.cap_rate.rate_pct}%</h3>
                            <small>Break-even: ${prof.break_even_occupancy.rate_pct}% occupancy</small>
                        </div>
                    </div>
                </div>
            </div>

            <div class="card mb-3">
                <div class="card-header"><h5 class="mb-0"><i class="fas fa-chart-line"></i> 5-Year Equity Projection</h5></div>
                <div class="card-body">
                    <table class="table table-sm table-hover">
                        <thead><tr><th>Year</th><th>Property Value</th><th>Equity</th><th>Loan Balance</th><th>Cumulative Cash Flow</th></tr></thead>
                        <tbody>
                            ${fiveYr.map(y => `
                                <tr>
                                    <td><strong>Year ${y.year}</strong></td>
                                    <td>$${y.property_value.toLocaleString()}</td>
                                    <td class="text-success">$${y.equity.toLocaleString()}</td>
                                    <td>$${y.loan_balance.toLocaleString()}</td>
                                    <td class="${y.cumulative_cash_flow >= 0 ? 'text-success' : 'text-warning'}">$${y.cumulative_cash_flow.toLocaleString()}</td>
                                </tr>
                            `).join('')}
                        </tbody>
                    </table>
                </div>
            </div>

            <div class="card mb-3">
                <div class="card-header bg-dark text-white"><h5 class="mb-0"><i class="fas fa-gift"></i> Additional Income & Savings</h5></div>
                <div class="card-body">
                    <div class="row">
                        <div class="col-md-3 text-center">
                            <h5 class="text-success">$${subs.ssvf_landlord_incentive.amount.toLocaleString()}</h5>
                            <small>SSVF Landlord Bonus (one-time)</small>
                        </div>
                        <div class="col-md-3 text-center">
                            <h5 class="text-success">$${subs.solar_property_tax_savings.annual_savings.toLocaleString()}/yr</h5>
                            <small>Solar Tax Exemption</small>
                        </div>
                        <div class="col-md-3 text-center">
                            <h5 class="text-success">$${subs.vacancy_savings_vs_market.annual_savings.toLocaleString()}/yr</h5>
                            <small>HUD-VASH Vacancy Savings</small>
                        </div>
                        <div class="col-md-3 text-center">
                            <h5 class="text-info">Net Metering</h5>
                            <small>Excess solar sold to Georgia Power</small>
                        </div>
                    </div>
                </div>
            </div>

            <div class="card mb-3">
                <div class="card-header"><h5 class="mb-0"><i class="fas fa-shield-alt"></i> Lender Risk Mitigation</h5></div>
                <div class="card-body">
                    <div class="row">
                        ${Object.entries(risk).map(([key, value]) => `
                            <div class="col-md-6 mb-2">
                                <div class="d-flex align-items-start">
                                    <i class="fas fa-check-circle text-success mt-1 me-2"></i>
                                    <div><strong>${key.replace(/_/g, ' ').replace(/\b\w/g, l => l.toUpperCase())}:</strong> ${value}</div>
                                </div>
                            </div>
                        `).join('')}
                    </div>
                </div>
            </div>

            <div class="d-grid gap-2 d-md-flex justify-content-md-center mt-3">
                <button class="btn btn-outline-primary" onclick="window.open('${API_BASE}/project/financial-analysis/lot/${lotId}?rent_per_unit=1950', '_blank')">
                    <i class="fas fa-code"></i> View Raw JSON
                </button>
                <button class="btn btn-outline-success" onclick="window.open('${API_BASE}/project/package/va_lender?owner_name=Keith%20Ransom&lot_id=${lotId}&rent_per_unit=1950', '_blank')">
                    <i class="fas fa-file-alt"></i> Lender Package
                </button>
                <button class="btn btn-outline-warning" onclick="window.open('${API_BASE}/project/package/contractor?owner_name=Keith%20Ransom&lot_id=${lotId}&rent_per_unit=1950', '_blank')">
                    <i class="fas fa-hard-hat"></i> Contractor Package
                </button>
                <button class="btn btn-outline-info" onclick="window.open('${API_BASE}/project/package/design_build?owner_name=Keith%20Ransom&lot_id=${lotId}&rent_per_unit=1950', '_blank')">
                    <i class="fas fa-drafting-compass"></i> Design-Build Package
                </button>
            </div>
        `;

        resultsContainer.style.display = 'block';
        resultsContainer.scrollIntoView({ behavior: 'smooth' });
        showToast('Success', 'Financial package loaded', 'success');

    } catch (error) {
        console.error('Error loading financial package:', error);
        showToast('Error', 'Failed to load financial package', 'error');
    } finally {
        showLoading(false);
    }
}

// Initialize app when DOM is ready
console.log('Brookhaven Bungalow Court App Script Loaded');