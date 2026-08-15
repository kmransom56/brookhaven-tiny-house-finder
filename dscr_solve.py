# Base Fixed Costs
land_cost = 140000
construction_cost = 400000 
microgrid_cost = 45000     
soft_costs = 25000         
total_project_cost = land_cost + construction_cost + microgrid_cost + soft_costs

# Loan & Debt Service
total_loan = total_project_cost
va_funding_fee = total_loan * 0.033 
financed_loan_amount = total_loan + va_funding_fee

rate = 0.065 / 12
n_payments = 360
annual_debt_service = (financed_loan_amount * (rate * (1 + rate)**n_payments) / ((1 + rate)**n_payments - 1)) * 12

target_dscr = 1.50
target_noi = annual_debt_service * target_dscr

fixed_opex = 1800 + 6500 + 3500 + 3000

required_annual_gross = (target_noi + fixed_opex) / 0.95
required_monthly_gross = required_annual_gross / 12
required_rent_per_unit = required_monthly_gross / 3

print(f"=== THE MATH TO HIT A 1.50 DSCR ===")
print(f"Annual Debt Service: ${annual_debt_service:,.2f}")
print(f"Required Target NOI: ${target_noi:,.2f}")
print(f"Required Rent Per Unit (3 units): ${required_rent_per_unit:,.2f}/month")

print("\n=== STRATEGY: MID-TERM RENTALS (TRAVEL NURSES) ===")
mid_term_rent = 2600
mid_term_gross = mid_term_rent * 3 * 12
mid_term_noi = (mid_term_gross * 0.95) - fixed_opex
mid_term_dscr = mid_term_noi / annual_debt_service
mid_term_cash_flow = mid_term_noi - annual_debt_service

print(f"Projected Rent: ${mid_term_rent:,.2f}/mo (Furnished, Utilities Included)")
print(f"New Annual NOI: ${mid_term_noi:,.2f}")
print(f"New DSCR: {mid_term_dscr:.2f}")
print(f"Monthly Net Cash Flow (Profit): ${(mid_term_cash_flow / 12):,.2f}")