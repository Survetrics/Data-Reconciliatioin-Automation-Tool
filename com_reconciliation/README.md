# Financial Data Reconciliation

A password-protected web page that checks bank / UPI statements against the internal ledger
(`transactions-report.xlsx`) and lists what matches, what differs and what is missing on either side.

## Run on your own PC

```bash
python -m venv .venv
.venv\Scripts\activate            # Linux/Mac: source .venv/bin/activate
pip install -r requirements.txt
set APP_PASSWORD=a-password-of-12-or-more
set LOCAL_DEV=1                    # only on your own PC (plain http)
python run.py
```

Open <http://127.0.0.1:5000>. Any user name works with the password.

## Deploy on Render

Render -> New -> Blueprint -> select this repo (it reads `render.yaml` in the repo root). Render makes up
`APP_PASSWORD`; read it in the service's Environment page. Keep it at **one worker**: the files a person has
loaded live in that process. They are deleted after 30 idle minutes or when the server restarts.

With Docker: `APP_PASSWORD=... docker compose up`, then open <http://localhost:8000>.

## How rows are matched

A bank row matches a ledger entry when the member ID, the date, the direction (money in / money out) and the
amount agree. Several rows that add up to one entry, or one row covering several members, also match.

- Text dates are read day first (`05/11/2026` is 5 November), unless the column can only be month first.
- A transaction with the same bank reference is loaded once, even from two files. Rows without a
  reference are all kept.
- Bank rows with a member ID but no readable date are listed as unmatched.
- Ledger entries in the bank files' period with no bank row are listed separately. Cash is normal there.

## Files

```
flask_app.py                     web page, password, uploads, downloads
src/utils/parsers.py             reads .csv / .xlsx / .xls and finds the header row
src/services/reconciliation.py   loading and matching
src/repositories, src/models     the per-visitor SQLite database
tests/                           python -m pytest
```
