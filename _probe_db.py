import sqlite3

con = sqlite3.connect(r"C:\Users\Administrator\myagent\sessions.db")
con.row_factory = sqlite3.Row
rows = list(con.execute(
    "select session_id, role, substr(content,1,800) as c, created_at from messages order by id desc limit 40"
))
for r in reversed(rows):
    print(f"[{r['created_at']}] {r['session_id'][:8]} {r['role']}: {r['c']}")
    print("---")
