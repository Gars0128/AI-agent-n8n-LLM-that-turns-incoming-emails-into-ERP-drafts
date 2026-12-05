"""Wipe what the workflow created, so a demo run starts clean. Seed data (items, customers, suppliers) stays.

Deletes: draft Sales Orders / Purchase Invoices, Leads, Issues in ERPNext; the email log in Postgres.
Usage: python scripts/reset_demo.py
"""
import subprocess

ERP_SNIPPET = """
import frappe
frappe.init(site="frontend"); frappe.connect()
for dt, flt in (("Sales Order", {"docstatus": 0}), ("Purchase Invoice", {"docstatus": 0}), ("Lead", {}), ("Issue", {})):
    names = frappe.get_all(dt, filters=flt, pluck="name")
    for n in names:
        frappe.delete_doc(dt, n, force=1, ignore_permissions=True)
    print(f"deleted {len(names):3} {dt}")
frappe.db.commit()
"""

subprocess.run(["docker", "exec", "-i", "-w", "/home/frappe/frappe-bench/sites", "erpnext-backend-1",
                "/home/frappe/frappe-bench/env/bin/python", "-"], input=ERP_SNIPPET, text=True, check=True)
subprocess.run(["docker", "exec", "inbox-to-erp-postgres-1", "psql", "-U", "inbox", "-d", "inbox_log", "-c",
                "truncate email_log"], check=True)
