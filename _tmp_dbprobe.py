import sqlite3
c = sqlite3.connect("file:sessions.db?mode=ro", uri=True)
tabs = [r[0] for r in c.execute("select name from sqlite_master where type='table'")]
print("tables:", tabs)
for t in tabs:
    try:
        n = c.execute(f"select count(*) from {t}").fetchone()[0]
    except Exception as e:
        n = e
    print(f"  {t}: {n}")
