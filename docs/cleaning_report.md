# IPL Data Cleaning Report

> Generated from the raw Cricsheet archive. Clean file: `data/clean/ipl_ball_by_ball.csv`

## 1. Summary

| metric | before | after |
| --- | --- | --- |
| Rows (deliveries) | 295,732 | 295,732 |
| Columns | 27 | 36 |
| Null cells | 3,787,556 | 0 |
| Exact duplicate rows | 0 | 0 |
| Unique team labels | 19 | 15 |
| Unique venue labels | 60 | 36 |
| Matches | 1243 | 1243 |
| Seasons | 19 | 19 |

## 2. Team name standardization

Old or alternate franchise names are mapped to one consistent name.

| original | standardized | deliveries |
| --- | --- | --- |
| Royal Challengers Bangalore | Royal Challengers Bengaluru | 56563 |
| Kings XI Punjab | Punjab Kings | 45129 |
| Delhi Daredevils | Delhi Capitals | 37511 |
| Rising Pune Supergiants | Rising Pune Supergiant | 3195 |

## 3. Venue name standardization

City suffixes are removed and renamed grounds are merged.

| original | standardized | deliveries |
| --- | --- | --- |
| Wankhede Stadium, Mumbai | Wankhede Stadium | 14280 |
| Feroz Shah Kotla | Arun Jaitley Stadium | 13950 |
| MA Chidambaram Stadium, Chepauk | MA Chidambaram Stadium | 11760 |
| Rajiv Gandhi International Stadium, Uppal | Rajiv Gandhi International Stadium | 11604 |
| MA Chidambaram Stadium, Chepauk, Chennai | MA Chidambaram Stadium | 9961 |
| Narendra Modi Stadium, Ahmedabad | Narendra Modi Stadium | 9778 |
| Punjab Cricket Association Stadium, Mohali | Punjab Cricket Association IS Bindra Stadium | 8266 |
| Arun Jaitley Stadium, Delhi | Arun Jaitley Stadium | 7260 |
| Eden Gardens, Kolkata | Eden Gardens | 6948 |
| Bharat Ratna Shri Atal Bihari Vajpayee Ekana Cricket Stadium, Lucknow | Ekana Cricket Stadium | 6904 |
| Rajiv Gandhi International Stadium, Uppal, Hyderabad | Rajiv Gandhi International Stadium | 6203 |
| M Chinnaswamy Stadium, Bengaluru | M Chinnaswamy Stadium | 5727 |
| Sawai Mansingh Stadium, Jaipur | Sawai Mansingh Stadium | 5024 |
| Dr DY Patil Sports Academy, Mumbai | Dr DY Patil Sports Academy | 4905 |
| Brabourne Stadium, Mumbai | Brabourne Stadium | 4057 |
| Subrata Roy Sahara Stadium | Maharashtra Cricket Association Stadium | 3825 |
| M.Chinnaswamy Stadium | M Chinnaswamy Stadium | 3494 |
| Maharashtra Cricket Association Stadium, Pune | Maharashtra Cricket Association Stadium | 3120 |
| Dr. Y.S. Rajasekhara Reddy ACA-VDCA Cricket Stadium | ACA-VDCA Cricket Stadium | 3037 |
| Sardar Patel Stadium, Motera | Narendra Modi Stadium | 2893 |
| Punjab Cricket Association IS Bindra Stadium, Mohali | Punjab Cricket Association IS Bindra Stadium | 2574 |
| Maharaja Yadavindra Singh International Cricket Stadium, Mullanpur | Maharaja Yadavindra Singh International Cricket Stadium | 2313 |
| Himachal Pradesh Cricket Association Stadium, Dharamsala | Himachal Pradesh Cricket Association Stadium | 2302 |
| Zayed Cricket Stadium, Abu Dhabi | Sheikh Zayed Stadium | 1874 |
| Barsapara Cricket Stadium, Guwahati | Barsapara Cricket Stadium | 1799 |
| Maharaja Yadavindra Singh International Cricket Stadium, New Chandigarh | Maharaja Yadavindra Singh International Cricket Stadium | 1736 |
| Punjab Cricket Association IS Bindra Stadium, Mohali, Chandigarh | Punjab Cricket Association IS Bindra Stadium | 1207 |
| Dr. Y.S. Rajasekhara Reddy ACA-VDCA Cricket Stadium, Visakhapatnam | ACA-VDCA Cricket Stadium | 963 |
| Vidarbha Cricket Association Stadium, Jamtha | Vidarbha Cricket Association Stadium | 742 |
| Shaheed Veer Narayan Singh International Stadium, Raipur | Shaheed Veer Narayan Singh International Stadium | 500 |

## 4. Missing values

Nulls in the raw data are structural: a blank extras column means zero, and blank wicket/fielder columns mean the event did not happen.

| column | before | after | strategy |
| --- | --- | --- | --- |
| other_wicket_type | 295732 | 0 | Filled with 'none' (column empty in source data) |
| other_player_dismissed | 295732 | 0 | Filled with 'none' (column empty in source data) |
| penalty | 295730 | 0 | Filled with 0 (no penalty runs) |
| fielder_3 | 295719 | 0 | Filled with 'none' (no fielder involved) |
| non_boundary | 295703 | 0 | Filled with False |
| fielder_2 | 295200 | 0 | Filled with 'none' (no fielder involved) |
| byes | 294987 | 0 | Filled with 0 (no byes) |
| noballs | 294506 | 0 | Filled with 0 (no no-ball runs) |
| legbyes | 291326 | 0 | Filled with 0 (no leg-byes) |
| wides | 285856 | 0 | Filled with 0 (no wide runs) |
| fielder_1 | 285011 | 0 | Filled with 'none' (no fielder involved) |
| player_dismissed | 281027 | 0 | Filled with 'none' (no batter dismissed) |
| wicket_type | 281027 | 0 | Filled with 'none' (no wicket on the delivery) |

## 5. Data type changes

| column | before | after |
| --- | --- | --- |
| season | object | string |
| start_date | object | datetime64[ns] |
| venue | object | string |
| batting_team | object | string |
| bowling_team | object | string |
| striker | object | string |
| non_striker | object | string |
| bowler | object | string |
| wides | float64 | int64 |
| noballs | float64 | int64 |
| byes | float64 | int64 |
| legbyes | float64 | int64 |
| penalty | float64 | int64 |
| non_boundary | object | bool |
| wicket_type | object | string |
| player_dismissed | object | string |
| other_wicket_type | float64 | string |
| other_player_dismissed | float64 | string |
| fielder_1 | object | string |
| fielder_2 | object | string |
| fielder_3 | object | string |

## 6. Derived columns

| column | description |
| --- | --- |
| season_year | Calendar year of the match (from start_date). |
| over_number | 1-based over number, derived from the over part of ball. |
| delivery_in_over | 1-based delivery number within the over, derived from ball. |
| actual_delivery_in_over | Numeric delivery part of actual_delivery (scorecard ball number). |
| is_super_over | True when innings > 2 (super over). |
| is_wicket | True when a batter was dismissed; retired hurt is not a wicket. |
| total_runs | runs_off_bat + extras (includes wides, no-balls, byes, leg-byes, penalty). |
| is_wide | True when the delivery was a wide. |
| is_no_ball | True when the delivery was a no-ball. |

## 7. Output

- **Path:** `data/clean/ipl_ball_by_ball.csv`
- **Rows:** 295,732 deliveries
- **Matches:** 1,243
- **Seasons:** 19 (2007/08 to 2026)
- **Date range:** 2008-04-18 to 2026-05-31
- **File size:** 62.9 MB

## 8. Validation

- No null cells remain.
- No exact duplicate rows remain.
- No duplicate (match_id, innings, ball) keys remain.
- All teams are in the 15-team canonical set.
- All venues are in the 36-venue canonical set.
- Over numbers are in the 1-20 range.
- Rows are sorted by match_id, innings, over_number, and delivery_in_over.

## 9. Notes

- `ball` and `actual_delivery` are kept as text because values such as `0.10` and `0.11` are over.delivery labels, not ordinary decimals.
- `actual_delivery` tracks the scorecard ball number and differs from `ball` after wides/no-balls; `actual_delivery_in_over` is its numeric split.
- `total_runs = runs_off_bat + extras`; `extras` is the sum of wides, no-balls, byes, leg-byes, and penalty runs.
- `is_wicket` excludes `retired hurt`, which is not credited as a wicket.
- `is_super_over` marks innings 3-6.
- Raw and clean data files are git-ignored and can be regenerated with `python -m src.download_data` and `python -m src.clean_data`.
