"""Name mappings and canonical values used when cleaning the IPL data."""

from __future__ import annotations

# Old or alternate franchise names -> one current/consistent name.
TEAM_NAME_MAP = {
    "Delhi Daredevils": "Delhi Capitals",
    "Kings XI Punjab": "Punjab Kings",
    "Royal Challengers Bangalore": "Royal Challengers Bengaluru",
    "Rising Pune Supergiants": "Rising Pune Supergiant",
}

# Venue aliases -> one consistent ground name.
# City suffixes are removed; renamed grounds use their current name.
VENUE_NAME_MAP = {
    "Arun Jaitley Stadium, Delhi": "Arun Jaitley Stadium",
    "Feroz Shah Kotla": "Arun Jaitley Stadium",
    "Barsapara Cricket Stadium, Guwahati": "Barsapara Cricket Stadium",
    "Bharat Ratna Shri Atal Bihari Vajpayee Ekana Cricket Stadium, Lucknow": "Ekana Cricket Stadium",
    "Brabourne Stadium, Mumbai": "Brabourne Stadium",
    "Dr DY Patil Sports Academy, Mumbai": "Dr DY Patil Sports Academy",
    "Dr. Y.S. Rajasekhara Reddy ACA-VDCA Cricket Stadium": "ACA-VDCA Cricket Stadium",
    "Dr. Y.S. Rajasekhara Reddy ACA-VDCA Cricket Stadium, Visakhapatnam": "ACA-VDCA Cricket Stadium",
    "Eden Gardens, Kolkata": "Eden Gardens",
    "Himachal Pradesh Cricket Association Stadium, Dharamsala": "Himachal Pradesh Cricket Association Stadium",
    "M Chinnaswamy Stadium, Bengaluru": "M Chinnaswamy Stadium",
    "M.Chinnaswamy Stadium": "M Chinnaswamy Stadium",
    "MA Chidambaram Stadium, Chepauk": "MA Chidambaram Stadium",
    "MA Chidambaram Stadium, Chepauk, Chennai": "MA Chidambaram Stadium",
    "Maharaja Yadavindra Singh International Cricket Stadium, Mullanpur": "Maharaja Yadavindra Singh International Cricket Stadium",
    "Maharaja Yadavindra Singh International Cricket Stadium, New Chandigarh": "Maharaja Yadavindra Singh International Cricket Stadium",
    "Maharashtra Cricket Association Stadium, Pune": "Maharashtra Cricket Association Stadium",
    "Narendra Modi Stadium, Ahmedabad": "Narendra Modi Stadium",
    "Punjab Cricket Association IS Bindra Stadium, Mohali": "Punjab Cricket Association IS Bindra Stadium",
    "Punjab Cricket Association IS Bindra Stadium, Mohali, Chandigarh": "Punjab Cricket Association IS Bindra Stadium",
    "Punjab Cricket Association Stadium, Mohali": "Punjab Cricket Association IS Bindra Stadium",
    "Rajiv Gandhi International Stadium, Uppal": "Rajiv Gandhi International Stadium",
    "Rajiv Gandhi International Stadium, Uppal, Hyderabad": "Rajiv Gandhi International Stadium",
    "Sardar Patel Stadium, Motera": "Narendra Modi Stadium",
    "Sawai Mansingh Stadium, Jaipur": "Sawai Mansingh Stadium",
    "Shaheed Veer Narayan Singh International Stadium, Raipur": "Shaheed Veer Narayan Singh International Stadium",
    "Subrata Roy Sahara Stadium": "Maharashtra Cricket Association Stadium",
    "Vidarbha Cricket Association Stadium, Jamtha": "Vidarbha Cricket Association Stadium",
    "Wankhede Stadium, Mumbai": "Wankhede Stadium",
    "Zayed Cricket Stadium, Abu Dhabi": "Sheikh Zayed Stadium",
}

CANONICAL_TEAMS = frozenset(
    {
        "Chennai Super Kings",
        "Deccan Chargers",
        "Delhi Capitals",
        "Gujarat Lions",
        "Gujarat Titans",
        "Kochi Tuskers Kerala",
        "Kolkata Knight Riders",
        "Lucknow Super Giants",
        "Mumbai Indians",
        "Punjab Kings",
        "Pune Warriors",
        "Rajasthan Royals",
        "Rising Pune Supergiant",
        "Royal Challengers Bengaluru",
        "Sunrisers Hyderabad",
    }
)

CANONICAL_VENUES = frozenset(
    {
        "ACA-VDCA Cricket Stadium",
        "Arun Jaitley Stadium",
        "Barabati Stadium",
        "Barsapara Cricket Stadium",
        "Brabourne Stadium",
        "Buffalo Park",
        "De Beers Diamond Oval",
        "Dr DY Patil Sports Academy",
        "Dubai International Cricket Stadium",
        "Eden Gardens",
        "Ekana Cricket Stadium",
        "Green Park",
        "Himachal Pradesh Cricket Association Stadium",
        "Holkar Cricket Stadium",
        "JSCA International Stadium Complex",
        "Kingsmead",
        "M Chinnaswamy Stadium",
        "MA Chidambaram Stadium",
        "Maharaja Yadavindra Singh International Cricket Stadium",
        "Maharashtra Cricket Association Stadium",
        "Narendra Modi Stadium",
        "Nehru Stadium",
        "New Wanderers Stadium",
        "Newlands",
        "OUTsurance Oval",
        "Punjab Cricket Association IS Bindra Stadium",
        "Rajiv Gandhi International Stadium",
        "Saurashtra Cricket Association Stadium",
        "Sawai Mansingh Stadium",
        "Shaheed Veer Narayan Singh International Stadium",
        "Sharjah Cricket Stadium",
        "Sheikh Zayed Stadium",
        "St George's Park",
        "SuperSport Park",
        "Vidarbha Cricket Association Stadium",
        "Wankhede Stadium",
    }
)
