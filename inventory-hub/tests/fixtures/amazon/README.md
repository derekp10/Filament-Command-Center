# Amazon pages, captured for the Amazon parser's tests

Two real pages from Amazon, captured on 2026-03-03 while the Amazon parser (`external_parsers.AmazonParser`) was built. They sat at the repo root as `ddg_out.html` and `temp_amazon.html` until Group 68.1 moved them here (Derek, 2026-12-08: keep anything useful in case the Amazon parser is tried again).

- `search_B0FCF11L7Q.html`: Amazon's search results for "3D printer filament B0FCF11L7Q", as ScraperAPI fetched them. This is the page the parser reads: it finds the result whose `data-asin` is the ASIN and takes its title ("SUNLU PETG Filament Refill 1.75mm 4KG, …"). Its location line is Amazon's own guess for ScraperAPI's server; it holds no one's personal data.
- `bot_check.html`: the page Amazon shows a client it takes for a bot ("To discuss automated access to Amazon data please contact api-services-support@amazon.com"). The parser stops on it and reads nothing.

`tests/test_external_parsers.py` reads both, with no request sent.
