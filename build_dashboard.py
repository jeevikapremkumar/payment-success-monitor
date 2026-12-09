"""Inline data/dashboard_data.json into a single self-contained dashboard.html."""
import json
t = open("dashboard_template.html").read().replace("__DATA__", open("data/dashboard_data.json").read())
open("dashboard.html", "w").write(t)
