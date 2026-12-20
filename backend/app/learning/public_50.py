"""Catalog of 50+ diverse non-Excel public datasets for acquisition and offline training."""

from __future__ import annotations

from dataclasses import dataclass
from typing import List


@dataclass(frozen=True)
class PublicDatasetSpec:
    dataset_id: str
    domain: str
    source: str
    url: str
    fmt: str = "csv"  # csv | parquet | worldbank_json | zip_csv
    sep: str = ","
    inner_glob: str = "*.csv"


def _github_raw(repo: str, path: str) -> str:
    return f"https://raw.githubusercontent.com/{repo}/HEAD/{path}"


PUBLIC_50_CATALOG: List[PublicDatasetSpec] = [
    # 1-10: Finance, Banking, Economics & Business
    PublicDatasetSpec("uci-bank-marketing", "finance", "UCI ML Repository", "https://archive.ics.uci.edu/static/public/222/bank+marketing.zip", fmt="zip_csv", sep=";", inner_glob="bank-additional-full.csv"),
    PublicDatasetSpec("plotly-walmart-openings", "retail", "Plotly Datasets", _github_raw("plotly/datasets", "1962_2006_walmart_store_openings.csv")),
    PublicDatasetSpec("plotly-alcohol-consumption", "consumer", "Plotly Datasets", _github_raw("plotly/datasets", "2010_alcohol_consumption_by_country.csv")),
    PublicDatasetSpec("plotly-consumer-complaints", "business", "Plotly Datasets", _github_raw("plotly/datasets", "26k-consumer-complaints.csv")),
    PublicDatasetSpec("nyc-dcwp-payments", "finance", "NYC Open Data", "https://data.cityofnewyork.us/resource/2xab-argn.csv?$limit=10000"),
    PublicDatasetSpec("chicago-contracts", "government", "Chicago Data Portal", "https://data.cityofchicago.org/resource/rsxa-ify5.csv?$limit=10000"),
    PublicDatasetSpec("wb-population-total", "economics", "World Bank Open Data", "https://api.worldbank.org/v2/country/all/indicator/SP.POP.TOTL?format=json&per_page=10000", fmt="worldbank_json"),
    PublicDatasetSpec("wb-gdp-current-usd", "economics", "World Bank Open Data", "https://api.worldbank.org/v2/country/all/indicator/NY.GDP.MKTP.CD?format=json&per_page=10000", fmt="worldbank_json"),
    PublicDatasetSpec("wb-co2-per-capita", "climate", "World Bank Open Data", "https://api.worldbank.org/v2/country/all/indicator/EN.GHG.CO2.PC.CE.AR5?format=json&per_page=10000", fmt="worldbank_json"),
    PublicDatasetSpec("wb-unemployment-rate", "economics", "World Bank Open Data", "https://api.worldbank.org/v2/country/all/indicator/SL.UEM.TOTL.ZS?format=json&per_page=10000", fmt="worldbank_json"),

    # 11-20: Transport, Mobility & Urban Operations
    PublicDatasetSpec("nyc-taxi-yellow-2025-01", "transport", "NYC TLC", "https://d37ci6vzurychx.cloudfront.net/trip-data/yellow_tripdata_2025-01.parquet", fmt="parquet"),
    PublicDatasetSpec("nyc-taxi-green-2025-01", "transport", "NYC TLC", "https://d37ci6vzurychx.cloudfront.net/trip-data/green_tripdata_2025-01.parquet", fmt="parquet"),
    PublicDatasetSpec("nyc-restaurant-inspections", "hospitality", "NYC Open Data", "https://data.cityofnewyork.us/resource/43nn-pn8j.csv?$limit=10000"),
    PublicDatasetSpec("nyc-citywide-payroll", "hr", "NYC Open Data", "https://data.cityofnewyork.us/resource/k397-673e.csv?$limit=10000"),
    PublicDatasetSpec("nyc-job-postings", "hr", "NYC Open Data", "https://data.cityofnewyork.us/resource/kpav-sd4t.csv?$limit=10000"),
    PublicDatasetSpec("chicago-employees", "hr", "Chicago Data Portal", "https://data.cityofchicago.org/resource/xzkq-xp2w.csv?$limit=10000"),
    PublicDatasetSpec("chicago-food-inspections", "hospitality", "Chicago Data Portal", "https://data.cityofchicago.org/resource/4ijn-s7e5.csv?$limit=10000"),
    PublicDatasetSpec("chicago-business-licenses", "business", "Chicago Data Portal", "https://data.cityofchicago.org/resource/r5kz-chrr.csv?$limit=10000"),
    PublicDatasetSpec("chicago-building-permits", "real_estate", "Chicago Data Portal", "https://data.cityofchicago.org/resource/ydr8-5enu.csv?$limit=10000"),
    PublicDatasetSpec("plotly-world-gdp", "economics", "Plotly Datasets", _github_raw("plotly/datasets", "2014_world_gdp_with_codes.csv")),

    # 21-35: Seaborn & Plotly Open Public Datasets
    PublicDatasetSpec("seaborn-tips", "hospitality", "Seaborn Data", _github_raw("mwaskom/seaborn-data", "tips.csv")),
    PublicDatasetSpec("seaborn-titanic", "demographics", "Seaborn Data", _github_raw("mwaskom/seaborn-data", "titanic.csv")),
    PublicDatasetSpec("seaborn-diamonds", "retail", "Seaborn Data", _github_raw("mwaskom/seaborn-data", "diamonds.csv")),
    PublicDatasetSpec("seaborn-flights", "transport", "Seaborn Data", _github_raw("mwaskom/seaborn-data", "flights.csv")),
    PublicDatasetSpec("seaborn-mpg", "automotive", "Seaborn Data", _github_raw("mwaskom/seaborn-data", "mpg.csv")),
    PublicDatasetSpec("seaborn-penguins", "ecology", "Seaborn Data", _github_raw("mwaskom/seaborn-data", "penguins.csv")),
    PublicDatasetSpec("seaborn-planets", "astronomy", "Seaborn Data", _github_raw("mwaskom/seaborn-data", "planets.csv")),
    PublicDatasetSpec("seaborn-taxis", "transport", "Seaborn Data", _github_raw("mwaskom/seaborn-data", "taxis.csv")),
    PublicDatasetSpec("seaborn-healthexp", "healthcare", "Seaborn Data", _github_raw("mwaskom/seaborn-data", "healthexp.csv")),
    PublicDatasetSpec("seaborn-car-crashes", "safety", "Seaborn Data", _github_raw("mwaskom/seaborn-data", "car_crashes.csv")),
    PublicDatasetSpec("seaborn-exercise", "fitness", "Seaborn Data", _github_raw("mwaskom/seaborn-data", "exercise.csv")),
    PublicDatasetSpec("seaborn-attention", "psychology", "Seaborn Data", _github_raw("mwaskom/seaborn-data", "attention.csv")),
    PublicDatasetSpec("seaborn-dowjones", "finance", "Seaborn Data", _github_raw("mwaskom/seaborn-data", "dowjones.csv")),
    PublicDatasetSpec("seaborn-seaice", "climate", "Seaborn Data", _github_raw("mwaskom/seaborn-data", "seaice.csv")),
    PublicDatasetSpec("plotly-gapminder", "economics", "Plotly Datasets", _github_raw("plotly/datasets", "gapminderDataFiveYear.csv")),

    # 36-50: Plotly & Vega Open Datasets (Stocks, Housing, Healthcare, Retail, Weather, Energy)
    PublicDatasetSpec("plotly-stocks", "finance", "Plotly Datasets", _github_raw("plotly/datasets", "finance-charts-apple.csv")),
    PublicDatasetSpec("plotly-2014-us-cities", "demographics", "Plotly Datasets", _github_raw("plotly/datasets", "2014_us_cities.csv")),
    PublicDatasetSpec("plotly-2011-us-ag-exports", "agriculture", "Plotly Datasets", _github_raw("plotly/datasets", "2011_us_ag_exports.csv")),
    PublicDatasetSpec("plotly-diabetes", "healthcare", "Plotly Datasets", _github_raw("plotly/datasets", "diabetes.csv")),
    PublicDatasetSpec("plotly-wine-reviews", "retail", "Plotly Datasets", _github_raw("plotly/datasets", "winequality-red.csv")),
    PublicDatasetSpec("plotly-tesla-stock", "finance", "Plotly Datasets", _github_raw("plotly/datasets", "tesla-stock-price.csv")),
    PublicDatasetSpec("plotly-wind-speed", "energy", "Plotly Datasets", _github_raw("plotly/datasets", "wind_speed_laurel_nebraska.csv")),
    PublicDatasetSpec("plotly-school-earnings", "education", "Plotly Datasets", _github_raw("plotly/datasets", "school_earnings.csv")),
    PublicDatasetSpec("plotly-airport-traffic", "transport", "Plotly Datasets", _github_raw("plotly/datasets", "2011_february_us_airport_traffic.csv")),
    PublicDatasetSpec("plotly-mtcars", "automotive", "Plotly Datasets", _github_raw("plotly/datasets", "mtcars.csv")),
    PublicDatasetSpec("vega-cars", "automotive", "Vega Datasets", _github_raw("vega/vega-datasets", "data/cars.json"), fmt="json_records"),
    PublicDatasetSpec("vega-seattle-weather", "climate", "Vega Datasets", _github_raw("vega/vega-datasets", "data/seattle-weather.csv")),
    PublicDatasetSpec("vega-movies", "media", "Vega Datasets", _github_raw("vega/vega-datasets", "data/movies.json"), fmt="json_records"),
    PublicDatasetSpec("vega-airports", "transport", "Vega Datasets", _github_raw("vega/vega-datasets", "data/airports.csv")),
    PublicDatasetSpec("vega-barley", "agriculture", "Vega Datasets", _github_raw("vega/vega-datasets", "data/barley.json"), fmt="json_records"),

    # 51-56: Extra verified datasets
    PublicDatasetSpec("vega-stocks", "finance", "Vega Datasets", _github_raw("vega/vega-datasets", "data/stocks.csv")),
    PublicDatasetSpec("vega-population", "demographics", "Vega Datasets", _github_raw("vega/vega-datasets", "data/population.json"), fmt="json_records"),
    PublicDatasetSpec("vega-disasters", "safety", "Vega Datasets", _github_raw("vega/vega-datasets", "data/disasters.csv")),
    PublicDatasetSpec("vega-us-employment", "economics", "Vega Datasets", _github_raw("vega/vega-datasets", "data/us-employment.csv")),
    PublicDatasetSpec("uci-wine-quality", "food", "UCI ML Repository", "https://archive.ics.uci.edu/static/public/186/wine+quality.zip", fmt="zip_csv", sep=";", inner_glob="winequality-red.csv"),
    PublicDatasetSpec("seaborn-iris", "ecology", "Seaborn Data", _github_raw("mwaskom/seaborn-data", "iris.csv")),
    PublicDatasetSpec("vega-birdstrikes", "safety", "Vega Datasets", _github_raw("vega/vega-datasets", "data/birdstrikes.csv")),
]
