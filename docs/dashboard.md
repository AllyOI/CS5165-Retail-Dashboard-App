# Dashboard (#6): questions and key findings

These cover the last 7 days of Aug–Dec, comparing 2019 with 2018, with no filters applied.

## Business questions
1. Are customers spending more or less over time?
2. Which product categories are becoming more popular?
3. Which customers are most valuable?

## Findings
- Sales rose 6.3% ($154,273 to $164,064). The main reason is bigger baskets: spend per trip went up 4.6% ($37.77 to $39.50), while the number of trips rose only 1.7% (4,084 to 4,154).
- November had the biggest gain (+17.4%). Thanksgiving and Black Friday 2019 fall inside the Nov 24–30 window, but Thanksgiving 2018 (Nov 22) does not. This is a lead for the extra credit (#9).
- September was the only month that declined (-4%).
- Growing categories: Grocery Staple (+$2.5k), Alcohol (+$1.9k, +28%), Household (+$1.7k, +17%).
- Shrinking categories: Pet (-12%), Frozen Food, Beef, Sausage, Deli.
- Loyalty members spend $566 per household, 2.2x what non-members spend ($259). Members' spending grew 8.6%, while non-members' fell 6.4%.
- The Central region declined while East, South and West grew. Spend per trip in Central dropped from $43.9 to $40.5.
- Larger households and households with more children spend more per household.

## Code
The `dashboard/` folder is a Flask blueprint at /dashboard. `dashboard_data.py` runs the SQL queries and produces the insight text. The template draws the charts as plain SVG with no chart library. The filters are region, loyalty, income and department, and the breakdown chart can be switched between segments.