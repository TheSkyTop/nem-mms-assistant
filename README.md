# NEM MMS Assistant

Browser and CLI assistant for AEMO NEM MMS data. It downloads or reads AEMO ZIP/CSV files, parses MMSDM `I`/`D` records, stores data in SQLite, and lets users ask common questions without writing SQL.

## Quick start

```powershell
python -m nem_dispatch_prices init-db data\nem_prices.sqlite
python -m nem_dispatch_prices import-month 2024-01 --db data\nem_prices.sqlite
python -m nem_dispatch_prices import-range "2024/01/01 00:05:00" "2024/01/02 00:00:00" --db data\nem_prices.sqlite
python -m nem_dispatch_prices query --db data\nem_prices.sqlite --region NSW1 --limit 10
```

You can also import a local file:

```powershell
python -m nem_dispatch_prices import-file C:\path\PUBLIC_DVD_DISPATCHPRICE_202401010000.zip --db data\nem_prices.sqlite
```

## GUI

A small Tkinter GUI is available for the common workflow:

```powershell
python -m nem_dispatch_prices.gui
```

It can initialise the SQLite database, seed the example battery/generator watchlist, import dispatch prices, import bid data, preview recent regional prices, and export monthly bid comparison statistics to CSV. The GUI exposes the currently supported tables only: `DISPATCHPRICE`, `BIDDAYOFFER_D`, and `BIDPEROFFER_D`.

## Data source

Historical monthly archives are fetched from AEMO NEMWEB using the MMSDM archive layout:

```text
https://nemweb.com.au/Data_Archive/Wholesale_Electricity/MMSDM/YYYY/MMSDM_YYYY_MM/MMSDM_Historical_Data_SQLLoader/DATA/PUBLIC_DVD_DISPATCHPRICE_YYYYMM010000.zip
```

The importer is intentionally strict about loading only MMSDM `DISPATCHPRICE` records, but tolerant of column additions: unknown fields are retained as `TEXT` columns so newer AEMO extracts still load.

`import-range` follows the same cache-first pattern used by tools like NEMOSIS: it works out the monthly MMSDM archives needed for the requested interval, reuses files already present in `data/cache`, downloads missing files from NEMWEB, and imports only rows where `SETTLEMENTDATE > start_time` and `SETTLEMENTDATE <= end_time`. Use `--rebuild` to force a fresh download.

Use `--dispatch-day-padding` when the source search window should be expanded to NEM dispatch-day boundaries before downloading monthly archives, while still importing only the exact requested interval.

For August 2024 onward, AEMO MMSDM archives use the `PUBLIC_ARCHIVE#TABLE#FILE01#YYYYMM010000.zip` naming convention. The downloader handles that convention and will also try later chunks such as `FILE02` for large MMSDM tables.

## Schema

The main table is `dispatch_price`. Its primary key mirrors the AEMO MMS data model:

- `settlementdate`
- `intervention`
- `regionid`
- `runno`
- `dispatchinterval`

`rrp` is the settled regional reference price for the interval. `rop` is the original price before price adjustments. The table also includes FCAS price columns, APC flags, price status, OCD/MII status, and an `imports` audit table for loaded files.

This schema is based on `Electricity_Data_Model_Report_57.pdf`, section 11.21 `DISPATCHPRICE`, dated 23/04/2026.

## Battery vs traditional generator bids

The project also supports public bid data from the AEMO MMS model:

- `BIDDAYOFFER_D`: daily bid price bands and bid metadata.
- `BIDPEROFFER_D`: 5-minute bid availability by price band.

Seed an editable starting watchlist of example battery and traditional generator DUIDs:

```powershell
python -m nem_dispatch_prices seed-watchlist --db data\nem_prices.sqlite
```

For your own list, import a CSV with columns:

```text
duid,unit_name,unit_group,technology,regionid,notes
```

Then fetch bids for the watchlist:

```powershell
python -m nem_dispatch_prices import-bids-range "2024/01/01 00:05:00" "2024/01/07 23:55:00" --db data\nem_prices.sqlite --groups battery,traditional
```

The bid importer uses the NEMOSIS-style bid date generator. For older periods it reads cache-first monthly MMSDM archives for public `BIDDAYOFFER_D` and `BIDPEROFFER_D`, including the newer chunked archive filenames. For modern periods it scrapes the AEMO current bidding page and downloads `BIDMOVE_COMPLETE_YYYYMMDD` ZIP files, then parses the embedded `BIDDAYOFFER_D` and `BIDPEROFFER_D` records.

Supported table behavior is centralised in `nem_dispatch_prices/processing_maps.py`, following the NEMOSIS pattern of mapping each table to setup logic, search type, date columns, date generator, downloader, and target SQLite table.

Compare ENERGY bid availability and price-band weighted offer price:

```powershell
python -m nem_dispatch_prices bid-summary --db data\nem_prices.sqlite --groups battery,traditional --limit 50
```

Monthly bid statistics for the comparison set:

```powershell
python -m nem_dispatch_prices bid-monthly-stats --db data\nem_prices.sqlite --groups battery,traditional --bidtype ENERGY
```

This reports interval count, average maximum availability, average band availability, non-positive-price availability, weighted bid price, and bid volume in MWh.

The seeded watchlist is a starter list only. Review `unit_watchlist` and update it with the exact key batteries and traditional generators for your study.

## Ask Questions

You can query imported data with simple questions instead of writing SQL:

```powershell
python -m nem_dispatch_prices ask "latest 10 prices in NSW1" --db data\nem_prices.sqlite
python -m nem_dispatch_prices ask "average price in SA1 from 2024/01/01 to 2024/01/31" --db data\nem_prices.sqlite
python -m nem_dispatch_prices ask "compare battery and traditional energy bids from 2024/01/01 to 2024/02/01" --db data\nem_prices.sqlite
```

The first version uses safe built-in query templates for regional prices and monthly bid statistics. It does not execute arbitrary generated SQL.

The GUI includes the same question box and an **Ask Question** action.

Run the browser version locally:

```powershell
python -m nem_dispatch_prices.web
```

Open `http://127.0.0.1:8765/`. It supports the same question templates and can import the AEMO expected-closure workbook, joining closure year/site metadata to DUID-based bid answers.

## GitHub Pages website

The `docs/` folder contains a static product website that can be published with GitHub Pages. GitHub Pages cannot run the Python web app or SQLite database; it only hosts the public landing page. For the live assistant, run the app locally or deploy it to a Python-capable hosting service.

To publish the static site on GitHub:

1. Push this repository to GitHub.
2. Open **Settings > Pages**.
3. Set **Source** to the default branch and `/docs` folder.
4. Save, then open the GitHub Pages URL shown by GitHub.

On Windows you can also double-click `open_nem_mms_assistant.bat` from the project folder. It starts the local server and opens the browser at `http://127.0.0.1:8765/`.

The browser app includes a lightweight Dashboard:

- generator-list answers plot workbook longitude/latitude as capacity-sized bubbles;
- daily bid, price, quantity, and demand answers plot time-series curves;
- selecting a DUID opens a generator bid-and-dispatch panel with bid bands, regional RRP, regional demand, and dispatch quantity where available.

By default, the browser app can auto-load up to the latest month of dispatch price or bid data needed by a question, using the configured AEMO cache directory.

Core operational MMS data now includes:

- `DISPATCHPRICE`: RRP and FCAS prices.
- `BIDDAYOFFER_D` and `BIDPEROFFER_D`: bid price bands and bid quantities.
- `DISPATCHLOAD`: unit dispatch quantity such as `TOTALCLEARED`, `INITIALMW`, and availability.
- `DISPATCHREGIONSUM`: regional demand and available generation/load.
- `DISPATCH_UNIT_SCADA`: actual unit output.
- `DUDETAIL`: unit metadata, max capacity, TLF, and DLF where published.
