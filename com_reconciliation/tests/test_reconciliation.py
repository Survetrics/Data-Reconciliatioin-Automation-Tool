"""Run from com_reconciliation/:  python -m pytest"""
import base64
import importlib
import io
import os
import sys
from datetime import date, datetime
from pathlib import Path

import openpyxl
import pytest

os.environ.update(APP_PASSWORD="test-password-1", LOCAL_DEV="1")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import flask_app  # noqa: E402
from utils.parsers import to_date, to_float  # noqa: E402

BANK = ["Transaction ID", "Value Date", "Cr/Dr", "Transaction Amount(INR)", "Name", "Policy No/ Member ID"]
LEDGER = ["Account No", "Tranx ID", "Member Name", "Payment Mode", "Credit", "Debit", "Transaction Date"]
DAY = datetime(2026, 11, 5)
AUTH = {"Authorization": "Basic " + base64.b64encode(b"admin:test-password-1").decode()}


def bank(txn, amount=500, member="001-RD00001", day=DAY, way="CR"):
    return [txn, day, way, amount, "Asha", member]


def ledger(txn, credit=500, member="001-RD00001", day=DAY, debit=None):
    return [member, txn, "Asha", "Cash", credit, debit, day]


def book(header, rows):
    wb = openpyxl.Workbook()
    for r in [header] + rows:
        wb.active.append(r)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


class Tool:
    def __init__(self):
        self.c = flask_app.app.test_client()
        self.get("/")

    def get(self, url):
        return self.c.get(url, headers=AUTH)

    def load(self, kind, rows, name="file.xlsx", body=None):
        body = body or book(BANK if kind == "txn" else LEDGER, rows)
        self.c.post(f"/upload/{kind}", data={"files": (io.BytesIO(body), name)}, headers=AUTH,
                    content_type="multipart/form-data")
        return self.session["txn_summaries" if kind == "txn" else "member_summaries"][-1]

    def run(self, bank_rows, ledger_rows):
        self.load("txn", bank_rows, "bank.xlsx")
        self.load("member", ledger_rows, "ledger.xlsx")
        return self.reconcile()

    def reconcile(self):
        self.c.post("/run", headers=AUTH)
        assert self.get("/").status_code == 200
        assert self.session["result"], self.session["messages"]
        return self.session["result"]

    @property
    def session(self):
        return flask_app._SESSIONS[self.c.get_cookie("sid").value]


@pytest.fixture
def tool():
    flask_app._SESSIONS.clear()
    return Tool()


def counts(result):
    s = result["summary"]
    return s["matched"], s["partially_matched"], s["unmatched"]


# --- what already worked
def test_match_amount_difference_and_unknown_member(tool):
    r = tool.run([bank("TXN0001"), bank("TXN0002", 700, "001-RD00002"), bank("TXN0003", 900, "001-RD00009")],
                 [ledger("L1"), ledger("L2", 650, "001-RD00002")])
    assert counts(r) == (1, 1, 1)
    assert r["summary"]["discrepancy_amount"] == 50


def test_several_bank_rows_make_one_ledger_entry(tool):
    assert counts(tool.run([bank("TXN0001", 200), bank("TXN0002", 300)], [ledger("L1", 500)])) == (2, 0, 0)


def test_one_bank_row_for_two_members(tool):
    r = tool.run([bank("TXN0001", 900, "001-RD00001 001-RD00002")], [ledger("L1", 500), ledger("L2", 400, "001-RD00002")])
    assert counts(r) == (2, 0, 0)


# --- dates
@pytest.mark.parametrize("text", ["05/11/2026", "05-11-2026", "5/11/26", "2026-11-05", "2026-11-05 00:00:00", "05-Nov-2026"])
def test_text_dates_are_day_first(text):
    assert to_date(text) == date(2026, 11, 5)


def test_day_first_text_dates_match_the_ledger(tool):
    r = tool.run([bank("TXN0001", day="05/11/2026"), bank("TXN0002", day="25/11/2026")],
                 [ledger("L1"), ledger("L2", day=datetime(2026, 11, 25))])
    assert counts(r) == (2, 0, 0)


def test_a_column_that_is_clearly_month_first_is_read_that_way(tool):
    r = tool.run([bank("TXN0001", day="11/05/2026"), bank("TXN0002", day="11/25/2026")],
                 [ledger("L1"), ledger("L2", day=datetime(2026, 11, 25))])
    assert counts(r) == (2, 0, 0)


# --- direction
def test_money_out_is_not_matched_to_money_in(tool):
    r = tool.run([bank("TXN0001", way="DR")], [ledger("L1", 500)])
    assert counts(r) == (0, 1, 0)
    assert "money out" in r["details"][0]["issues"][0]


def test_money_out_matches_a_debit(tool):
    assert counts(tool.run([bank("TXN0001", way="DR")], [ledger("L1", None, debit=500)])) == (1, 0, 0)


def test_unknown_direction_still_matches(tool):
    assert counts(tool.run([bank("TXN0001", way=None)], [ledger("L1")])) == (1, 0, 0)


# --- duplicates
@pytest.mark.parametrize("second_name", ["bank.xlsx", "bank (1).xlsx"])
def test_same_file_twice_is_counted_once(tool, second_name):
    body = book(BANK, [bank("TXN0001"), bank(None, 300)])
    assert tool.load("txn", None, "bank.xlsx", body)["inserted"] == 2
    again = tool.load("txn", None, second_name, body)
    assert again["inserted"] == 0


def test_a_longer_statement_adds_only_the_new_rows(tool):
    tool.load("txn", [bank("TXN0001")], "week1.xlsx")
    assert tool.load("txn", [bank("TXN0001"), bank("TXN0002")], "week2.xlsx")["inserted"] == 1


def test_two_equal_deposits_without_an_id_are_both_kept(tool):
    assert counts(tool.run([bank(None), bank(None)], [ledger("L1"), ledger("L2")])) == (2, 0, 0)


def test_two_equal_ledger_rows_without_an_id_are_both_kept(tool):
    assert tool.load("member", [ledger(None), ledger(None)])["inserted"] == 2


def test_a_placeholder_is_not_an_id(tool):
    assert tool.load("txn", [bank("-"), bank("-")])["inserted"] == 2


def test_a_payment_and_its_reversal_are_both_kept(tool):
    assert tool.load("txn", [bank("TXN0001"), bank("TXN0001", way="DR")])["inserted"] == 2


def test_second_payment_against_one_ledger_entry_is_explained(tool):
    r = tool.run([bank("TXN0001"), bank("TXN0002")], [ledger("L1")])
    assert counts(r) == (1, 1, 0)
    assert "already matched" in r["details"][0]["issues"][0]
    assert r["summary"]["discrepancy_amount"] == 500


# --- nothing disappears silently
def test_bank_row_without_a_date_is_reported(tool):
    r = tool.run([bank("TXN0001", day=None), bank("TXN0002", 100, "001-RD00002")],
                 [ledger("L1"), ledger("L2", 100, "001-RD00002")])
    assert counts(r) == (1, 0, 1)
    assert "no readable date" in r["details"][0]["issues"][0]


def test_ledger_entry_without_bank_money_is_listed(tool):
    r = tool.run([bank("TXN0001")], [ledger("L1"), ledger("L2", 99999, "001-RD00002"),
                                     ledger("L3", 5, "001-RD00003", day=datetime(2025, 1, 1))])
    assert [(x["member_id"], x["credit"]) for x in r["ledger_only"]] == [("001-RD00002", 99999)]
    assert "001-RD00002" in tool.get("/").text
    assert "001-RD00002" in tool.get("/download/ledger_only").text


def test_ledger_entry_reported_as_a_difference_is_not_listed_twice(tool):
    assert tool.run([bank("TXN0001", 700)], [ledger("L1", 650)])["ledger_only"] == []


def test_old_excel_files_can_be_read():
    assert importlib.import_module("xlrd")


# --- login and sessions
def test_pages_need_the_password(tool):
    c = flask_app.app.test_client()
    assert c.get("/").status_code == 401
    assert c.post("/run").status_code == 401
    bad = {"Authorization": "Basic " + base64.b64encode(b"admin:wrong").decode()}
    assert c.get("/", headers=bad).status_code == 401
    assert c.get("/healthz").text == "ok"


def test_a_sixth_user_does_not_push_out_the_first(tool):
    others = [Tool() for _ in range(6)]
    assert len(others) == 6 and tool.session


# --- found by the independent review
def test_placeholder_ledger_ids_do_not_drop_entries(tool):
    assert tool.load("member", [ledger("-"), ledger("-", member="001-RD00002")])["inserted"] == 2


def test_unreadable_amount_is_never_matched(tool):
    r = tool.run([bank("TXN0001", "lots"), bank("TXN0002", 300), bank("TXN0003", 200)], [ledger("L1", 500)])
    assert counts(r) == (2, 1, 0)
    assert "amount could not be read" in r["details"][0]["issues"][0]


@pytest.mark.parametrize("text", ["1,000.00 Cr", "1,000.00 Cr.", "1000 DR", "Rs. 1,000", "\u20b91,000"])
def test_amounts_with_labels_are_read(text):
    assert to_float(text) == 1000


def test_words_are_not_a_reference(tool):
    assert tool.load("txn", [bank("BY CASH"), bank("BY CASH")])["inserted"] == 2


def test_one_member_twice_in_a_bulk_cell_keeps_both(tool):
    assert tool.load("txn", [bank("TXN0001", 1000, "001-RD00001 - 500 001-RD00001 - 500")])["inserted"] == 2


def test_csv_references_keep_every_digit(tool):
    head = ",".join(BANK) + "\n"
    line = "{},05/11/2026,CR,500,Asha,001-RD00001\n"
    first = (head + line.format("4123456789012345671") + line.format("4123456789012345672") + line.format("")).encode()
    assert tool.load("txn", None, "a.csv", first)["inserted"] == 3
    assert tool.load("txn", None, "b.csv", (head + line.format("4123456789012345671")).encode())["inserted"] == 0


def test_ledger_entry_without_a_date_is_listed(tool):
    r = tool.run([bank("TXN0001")], [ledger("L1"), ledger("L2", 77, "001-RD00002", day=None)])
    assert [(x["member_id"], x["date"]) for x in r["ledger_only"]] == [("001-RD00002", None)]


def test_shared_deposit_lists_each_members_share(tool):
    r = tool.run([bank("TXN0001", 1000, "001-RD00001 001-RD00002")], [ledger("L1", 600), ledger("L2", 400, "001-RD00002")])
    assert sorted(x["amount"] for x in r["matched_details"]) == [400, 600]


def test_rows_that_state_a_direction_are_matched_first(tool):
    r = tool.run([bank("TXN0001", way=None), bank("TXN0002", way="CR")], [ledger("L1", 500), ledger("L2", None, debit=500)])
    assert counts(r) == (2, 0, 0)
