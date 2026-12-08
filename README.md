# Therapeutic Device Clinical Study Database

## Set up

Use Windows, Python 3.14 and a running MySQL 8.0.46 server with the `mysql` client on your PATH. Clone the repository and open PowerShell in its root folder. The commands use the `root` account and port `13327`. If your MySQL server uses another port, replace `13327` below. Enter your MySQL password when prompted.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Create and load the database

The repository includes 44,411 frozen ClinicalTrials.gov JSON files in `data/studies/`. Run these commands to load them into an empty or new `ctgov_project` database. If loading stops early, rerun the second command to resume.

```powershell
mysql -h 127.0.0.1 -P 13327 -u root -p -e "SOURCE sql/schema.sql"
.\.venv\Scripts\python.exe src/load_studies.py --port 13327
```

## Run a query

Choose a file from `sql/q1.sql` through `sql/q7.sql`. For example, run Q4 from PowerShell.

```powershell
mysql -h 127.0.0.1 -P 13327 -u root -p ctgov_project -e "SOURCE sql/q4.sql"
```

## Open the website

```powershell
.\.venv\Scripts\python.exe web/run.py --db-port 13327
```

Open the [Clinical Study Explorer](http://127.0.0.1:5510/studies). Press `Ctrl+C` in PowerShell to stop the website.

## Run the index experiment

```powershell
.\.venv\Scripts\python.exe index_experiments/run_all.py --host 127.0.0.1 --port 13327 --user root
```

Each run writes individual timings and query plans to [docs/results.jsonl](docs/results.jsonl) and the summary to [docs/summary.json](docs/summary.json), overwriting the previous files.
