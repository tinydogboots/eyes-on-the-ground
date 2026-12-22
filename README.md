# What do they want?

A website that asks what clients are looking for, and lets the listings answer. It gathers open architecture, design and branding opportunities from other websites into one searchable page: calls for proposals, RFIs, private projects and competitions. Every listing links to its original notice.

## How it stays current
- **Up to three times an hour**, GitHub runs `collect.py hourly` and republishes the site. GitHub often skips runs, so expect gaps of an hour or more. SAM.gov, the state boards and all US city and county bid pages are read again once six hours have passed.
- **Every month**, `find_cities.py` rescans about 19,400 US city and county websites for new or moved bid pages.
- Each listing gets a plain English headline, written by a small open language model (Qwen3.5-4B) that runs on GitHub during the update. New listings show their official title until their headline is ready.
- An open page looks for new listings every five minutes. Closed listings drop off by themselves.

## Files
- `collect.py`: one function per source. To add a source, write a function that yields `item(...)` and add it to `SOURCES`.
- `headlines.py`: answers "What do they want?" for each listing. `start_writer.sh` starts the model it uses.
- `geography.py`: works out the state, or the country and continent.
- `own_pages.py`: reads bid pages that cities design themselves.
- `find_cities.py`: finds each place's bid page and platform, and writes `us_bid_pages.csv`.
- `us_places.txt`, `us_big_cities.txt`, `us_sites.txt`: pages and city websites added by hand.
- `site/index.html`: the website.

To add an official data feed, add a line to `FEEDS` in `collect.py`.

## Run it yourself
Needs Python 3.9 or later and nothing else.

    python3 collect.py
    python3 -m http.server 4173 --directory site
    python3 tests/test_collect.py

Private jobs are only listed when they state a budget of at least 3,000 US dollars.

Sites that ask automated readers to stay out, or that require a login, are not read.
