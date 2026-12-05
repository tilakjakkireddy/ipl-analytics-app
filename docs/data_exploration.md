# IPL Ball-by-Ball Data Exploration

> Generated on 2026-12-06 00:20 from the raw Cricsheet IPL archive.

**Source:** https://cricsheet.org/downloads/ (Men's IPL, CSV2 format)  
**Raw files:** `data/raw/matches`  
**Combined file used:** `all_matches.csv`

## 1. Dataset overview

| metric | value |
| --- | --- |
| Deliveries (rows) | 295,732 |
| Matches | 1,243 |
| Seasons | 19 (2007/08 to 2026) |
| Date range | 2008-04-18 to 2026-05-31 |
| Raw team labels | 19 |
| Raw venue labels | 60 |
| Columns | 27 |

## 2. Columns, data types, and missing values

The raw table has **295,732 rows and 27 columns**.

| column | dtype | null_count | null_pct |
| --- | --- | --- | --- |
| other_player_dismissed | float64 | 295732 | 100.0 |
| other_wicket_type | float64 | 295732 | 100.0 |
| penalty | float64 | 295730 | 100.0 |
| fielder_3 | object | 295719 | 100.0 |
| non_boundary | object | 295703 | 99.99 |
| fielder_2 | object | 295200 | 99.82 |
| byes | float64 | 294987 | 99.75 |
| noballs | float64 | 294506 | 99.59 |
| legbyes | float64 | 291326 | 98.51 |
| wides | float64 | 285856 | 96.66 |
| fielder_1 | object | 285011 | 96.37 |
| wicket_type | object | 281027 | 95.03 |
| player_dismissed | object | 281027 | 95.03 |
| bowling_team | object | 0 | 0.0 |
| striker | object | 0 | 0.0 |
| non_striker | object | 0 | 0.0 |
| ball | string | 0 | 0.0 |
| innings | int64 | 0 | 0.0 |
| venue | object | 0 | 0.0 |
| start_date | object | 0 | 0.0 |
| season | object | 0 | 0.0 |
| match_id | int64 | 0 | 0.0 |
| batting_team | object | 0 | 0.0 |
| actual_delivery | string | 0 | 0.0 |
| runs_off_bat | int64 | 0 | 0.0 |
| extras | int64 | 0 | 0.0 |
| bowler | object | 0 | 0.0 |

## 3. Duplicates

| check | count |
| --- | --- |
| Exact duplicate rows | 0 |
| Duplicate (match_id, innings, ball) | 0 |

## 4. Raw team names

**19 distinct labels** appear across the batting and bowling columns.

| team | deliveries |
| --- | --- |
| Mumbai Indians | 70066 |
| Kolkata Knight Riders | 65260 |
| Chennai Super Kings | 63950 |
| Rajasthan Royals | 59904 |
| Royal Challengers Bangalore | 56563 |
| Sunrisers Hyderabad | 50462 |
| Kings XI Punjab | 45129 |
| Delhi Daredevils | 37511 |
| Delhi Capitals | 28807 |
| Punjab Kings | 20700 |
| Gujarat Titans | 18515 |
| Deccan Chargers | 18073 |
| Lucknow Super Giants | 17458 |
| Pune Warriors | 10900 |
| Royal Challengers Bengaluru | 10836 |
| Gujarat Lions | 7111 |
| Rising Pune Supergiant | 3828 |
| Kochi Tuskers Kerala | 3196 |
| Rising Pune Supergiants | 3195 |

## 5. Raw venue names

**60 distinct labels** appear in the raw data.

| venue | deliveries |
| --- | --- |
| Eden Gardens | 17988 |
| Wankhede Stadium | 17591 |
| M Chinnaswamy Stadium | 14907 |
| Wankhede Stadium, Mumbai | 14280 |
| Feroz Shah Kotla | 13950 |
| MA Chidambaram Stadium, Chepauk | 11760 |
| Rajiv Gandhi International Stadium, Uppal | 11604 |
| Dubai International Cricket Stadium | 11229 |
| Sawai Mansingh Stadium | 11150 |
| MA Chidambaram Stadium, Chepauk, Chennai | 9961 |
| Narendra Modi Stadium, Ahmedabad | 9778 |
| Punjab Cricket Association Stadium, Mohali | 8266 |
| Arun Jaitley Stadium, Delhi | 7260 |
| Eden Gardens, Kolkata | 6948 |
| Sheikh Zayed Stadium | 6925 |
| Bharat Ratna Shri Atal Bihari Vajpayee Ekana Cricket Stadium, Lucknow | 6904 |
| Sharjah Cricket Stadium | 6672 |
| Rajiv Gandhi International Stadium, Uppal, Hyderabad | 6203 |
| M Chinnaswamy Stadium, Bengaluru | 5727 |
| Maharashtra Cricket Association Stadium | 5294 |
| Sawai Mansingh Stadium, Jaipur | 5024 |
| Dr DY Patil Sports Academy, Mumbai | 4905 |
| Brabourne Stadium, Mumbai | 4057 |
| Dr DY Patil Sports Academy | 3993 |
| Subrata Roy Sahara Stadium | 3825 |
| Kingsmead | 3643 |
| Rajiv Gandhi International Stadium | 3609 |
| M.Chinnaswamy Stadium | 3494 |
| Arun Jaitley Stadium | 3356 |
| Maharashtra Cricket Association Stadium, Pune | 3120 |
| Dr. Y.S. Rajasekhara Reddy ACA-VDCA Cricket Stadium | 3037 |
| Sardar Patel Stadium, Motera | 2893 |
| SuperSport Park | 2866 |
| Punjab Cricket Association IS Bindra Stadium, Mohali | 2574 |
| Brabourne Stadium | 2469 |
| Punjab Cricket Association IS Bindra Stadium | 2429 |
| Saurashtra Cricket Association Stadium | 2381 |
| Maharaja Yadavindra Singh International Cricket Stadium, Mullanpur | 2313 |
| Himachal Pradesh Cricket Association Stadium, Dharamsala | 2302 |
| Himachal Pradesh Cricket Association Stadium | 2159 |
| MA Chidambaram Stadium | 2130 |
| Holkar Cricket Stadium | 1965 |
| New Wanderers Stadium | 1940 |
| Zayed Cricket Stadium, Abu Dhabi | 1874 |
| Barsapara Cricket Stadium, Guwahati | 1799 |
| Maharaja Yadavindra Singh International Cricket Stadium, New Chandigarh | 1736 |
| Barabati Stadium | 1695 |
| St George's Park | 1677 |
| JSCA International Stadium Complex | 1671 |
| Newlands | 1539 |
| Shaheed Veer Narayan Singh International Stadium | 1431 |
| Punjab Cricket Association IS Bindra Stadium, Mohali, Chandigarh | 1207 |
| Nehru Stadium | 1155 |
| Dr. Y.S. Rajasekhara Reddy ACA-VDCA Cricket Stadium, Visakhapatnam | 963 |
| Green Park | 921 |
| Vidarbha Cricket Association Stadium, Jamtha | 742 |
| De Beers Diamond Oval | 726 |
| Buffalo Park | 715 |
| Shaheed Veer Narayan Singh International Stadium, Raipur | 500 |
| OUTsurance Oval | 500 |

## 6. Seasons

| season | matches | deliveries | first_date | last_date |
| --- | --- | --- | --- | --- |
| 2007/08 | 58 | 13489 | 2008-04-18 | 2008-06-01 |
| 2009 | 57 | 13606 | 2009-04-18 | 2009-05-24 |
| 2009/10 | 60 | 14498 | 2010-03-12 | 2010-04-25 |
| 2011 | 73 | 17013 | 2011-04-08 | 2011-05-28 |
| 2012 | 74 | 17767 | 2012-04-04 | 2012-05-27 |
| 2013 | 76 | 18177 | 2013-04-03 | 2013-05-26 |
| 2014 | 60 | 14300 | 2014-04-16 | 2014-06-01 |
| 2015 | 59 | 13652 | 2015-04-08 | 2015-05-24 |
| 2016 | 60 | 14096 | 2016-04-09 | 2016-05-29 |
| 2017 | 59 | 13862 | 2017-04-05 | 2017-05-21 |
| 2018 | 60 | 14286 | 2018-04-07 | 2018-05-27 |
| 2019 | 60 | 14312 | 2019-03-23 | 2019-05-12 |
| 2020/21 | 60 | 14559 | 2020-09-19 | 2020-11-10 |
| 2021 | 60 | 14425 | 2021-04-09 | 2021-10-15 |
| 2022 | 74 | 17912 | 2022-03-26 | 2022-05-29 |
| 2023 | 74 | 17863 | 2023-03-31 | 2023-05-29 |
| 2024 | 71 | 17103 | 2024-03-22 | 2024-05-26 |
| 2025 | 74 | 17285 | 2025-03-22 | 2025-06-03 |
| 2026 | 74 | 17527 | 2026-03-28 | 2026-05-31 |

## 7. Sample rows

| match_id | season | start_date | venue | innings | ball | batting_team | bowling_team | runs_off_bat | extras | wicket_type |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1082591 | 2017 | 2017-04-05 | Rajiv Gandhi International Stadium, Uppal | 1 | 0.1 | Sunrisers Hyderabad | Royal Challengers Bangalore | 0 | 0 |  |
| 1082591 | 2017 | 2017-04-05 | Rajiv Gandhi International Stadium, Uppal | 1 | 0.2 | Sunrisers Hyderabad | Royal Challengers Bangalore | 0 | 0 |  |
| 1082591 | 2017 | 2017-04-05 | Rajiv Gandhi International Stadium, Uppal | 1 | 0.3 | Sunrisers Hyderabad | Royal Challengers Bangalore | 4 | 0 |  |
| 1082591 | 2017 | 2017-04-05 | Rajiv Gandhi International Stadium, Uppal | 1 | 0.4 | Sunrisers Hyderabad | Royal Challengers Bangalore | 0 | 0 |  |
| 1082591 | 2017 | 2017-04-05 | Rajiv Gandhi International Stadium, Uppal | 1 | 0.5 | Sunrisers Hyderabad | Royal Challengers Bangalore | 0 | 2 |  |

## 8. Data quality checks

| check | result |
| --- | --- |
| Rows with unparseable start_date | 0 |
| Rows where ball is not over.delivery | 0 |
| Rows where actual_delivery is not over.delivery | 0 |
| Rows with delivery number above 6 (extras extend the over) | 10942 |
| Rows with actual_delivery number above 6 (rare source quirk) | 4 |
| Rows where extras equals the sum of extras columns | 100.00% |
| Exact duplicate rows | 0 |
| Duplicate (match_id, innings, ball) keys | 0 |
| Super-over deliveries (innings > 2) | 175 |
| Matches with a super over | 16 |
| Wides | 9876 |
| No-balls | 1226 |
| Retired hurt entries | 19 |
| Rows with runs_off_bat outside 0-6 | 0 |

## 9. Key findings

- The raw dataset has **295,732 deliveries** across **1,243 matches** and **19 seasons** (2007/08-2026).
- Team names are mostly clean, but **19 raw labels collapse to 15 franchises** after applying renames such as Delhi Daredevils -> Delhi Capitals, Kings XI Punjab -> Punjab Kings, and Royal Challengers Bangalore -> Royal Challengers Bengaluru.
- Venue names are messier: **60 raw labels collapse to 36 venues** after removing city suffixes and merging renamed grounds. For example, 'Feroz Shah Kotla' and 'Arun Jaitley Stadium, Delhi' are the same ground.
- Missing values are **structural**, not random: extras columns are blank when the value is zero, and wicket/fielder columns are blank when no wicket or fielder is involved. Key identifiers and dates have no nulls.
- `ball` is an `over.delivery` string, not a normal decimal. Values such as `0.10` and `0.11` occur when extras extend an over, so the column is read as text and split into over and delivery numbers during cleaning.
- `actual_delivery` tracks the scorecard ball number and can differ from `ball` after wides/no-balls. Both are preserved; `over_number` is derived from `ball`, and `actual_delivery_in_over` from `actual_delivery`.
- There are **no exact duplicate rows**, and **no duplicate (match_id, innings, ball) keys** once `ball` is read as text. Parsing `ball` as a float would create **42 false duplicate keys** because `0.10` becomes `0.1`.
- Super overs appear as innings 3-6: **175 deliveries in 16 matches**.
- `extras` is the total of wides, no-balls, byes, leg-byes, and penalty runs, so total runs per delivery can be calculated as `runs_off_bat + extras`.
