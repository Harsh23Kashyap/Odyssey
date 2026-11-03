"""Exact path selector and resume policy for run006 body-file cache reclaim."""

def selected_inventory_rows(rows):
 selected=[]
 seen=set()
 for row in rows:
  rel=row.get("path")
  parts=rel.split("/") if isinstance(rel,str) else []
  if len(parts)==5 and parts[:4]==["scenario","on-warm20","capture","uploaded-objects"] and parts[4].endswith(".body"):
   if rel in seen: raise ValueError("DUPLICATE_SELECTED_PATH")
   if any(not isinstance(row.get(k),int) or row[k]<0 for k in ("bytes","dev","inode","mtime_ns","mode")):
    raise ValueError("SELECTED_IDENTITY_FIELDS")
   if not isinstance(row.get("sha256"),str) or len(row["sha256"])!=64:
    raise ValueError("SELECTED_SHA")
   seen.add(rel);selected.append(row)
 if not selected: raise ValueError("NO_SELECTED_BODY_FILES")
 return sorted(selected,key=lambda r:r["path"])

def classify_journal(selected_rows, events, present_paths, archive_key):
 by_path={r["path"]:r for r in selected_rows}
 selected=set(by_path)
 state={}
 for event in events:
  path=event.get("path")
  if path not in selected: raise ValueError("JOURNAL_PATH_OUT_OF_SCOPE")
  row=by_path[path]
  expected={"bytes":row["bytes"],"sha256":row["sha256"],"dev":row["dev"],
   "inode":row["inode"],"mtime_ns":row["mtime_ns"],"archive_key":archive_key,
   "archive_member_path":path}
  if any(event.get(k)!=v for k,v in expected.items()): raise ValueError("JOURNAL_ROW_BINDING")
  kind=event.get("event")
  if kind=="STARTED":
   if path in state: raise ValueError("DUPLICATE_START")
   state[path]="STARTED"
  elif kind=="DONE":
   if state.get(path)!="STARTED": raise ValueError("DONE_WITHOUT_START")
   state[path]="DONE"
  else: raise ValueError("JOURNAL_EVENT_KIND")
 done={p for p,v in state.items() if v=="DONE"}
 for row in selected_rows:
  path=row["path"]
  if path in done:
   if path in present_paths: raise ValueError("DONE_SOURCE_REAPPEARED")
  elif path in state:
   if path not in present_paths: raise ValueError("STARTED_WITHOUT_DONE_SOURCE_MISSING")
  elif path not in present_paths:
   raise ValueError("UNJOURNALED_SOURCE_MISSING")
 return {"done":done,"pending":selected-done}
