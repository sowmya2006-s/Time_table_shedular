"""
engine/optimizer.py

Timetable optimizer using PuLP (binary integer programming).

How it works (high level):
- Read data files from backend/data/
- Build a list of "class sessions" to schedule: for each (batch, subject) we
  create required number of class instances (classes_per_week).
- Create binary decision variable:
    x[(sess_id, room_id, day, slot, faculty_id)] in {0,1}
  meaning: session sess_id is assigned to room_id on (day,slot) taught by faculty_id.
- Add constraints:
    * Each session is assigned exactly once.
    * Room capacity >= batch strength when assigned.
    * Faculty must teach only one session on a (day,slot).
    * Room can host only one session on a (day,slot).
    * Batch can attend only one session on a (day,slot).
    * Faculty weekly load not exceeded (optional soft/hard).
    * Fixed special classes are placed on their fixed (day,slot) and room optionally.
- Solve and export assignments to CSV.

Note: This is a baseline solver for small-to-medium datasets. For large colleges, consider
OR-Tools with CP-SAT or custom heuristics.
"""

import os
import pandas as pd
from pulp import LpProblem, LpVariable, LpMinimize, lpSum, LpBinary, PULP_CBC_CMD

# ---------- Configuration ----------
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # project root/engine/..
DATA_DIR = os.path.join(BASE_DIR, "backend", "data")  # backend/data/
OUTPUT_FILE = os.path.join(DATA_DIR, "generated_timetable.csv")

# Define days and time slots (you can change these)
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
SLOTS = [
    "09:00-10:00",
    "10:00-11:00",
    "11:00-12:00",
    "13:00-14:00",
    "14:00-15:00",
    "15:00-16:00"
]
# -----------------------------------


def read_data_from_csv(data_dir=DATA_DIR):
    """Read CSV files from backend/data. Returns dict of DataFrames."""
    def path(name):
        return os.path.join(data_dir, name)

    # Required files: batches.csv, faculty.csv, rooms.csv, subjects.csv, special_classes.csv (optional)
    batches = pd.read_csv(path("batches.csv"))
    faculty = pd.read_csv(path("faculty.csv"))
    rooms = pd.read_csv(path("rooms.csv"))
    subjects = pd.read_csv(path("subjects.csv"))

    # special_classes is optional; if not present, create empty DataFrame
    special_path = path("special_classes.csv")
    if os.path.exists(special_path):
        special = pd.read_csv(special_path)
    else:
        special = pd.DataFrame(columns=["class_id", "subject_name", "fixed_day", "fixed_time"])

    return {
        "batches": batches,
        "faculty": faculty,
        "rooms": rooms,
        "subjects": subjects,
        "special": special
    }


def build_sessions(batches_df, subjects_df):
    """
    Build list of sessions to schedule.
    Each session is a dict with:
      - sess_id (unique)
      - batch_id
      - subject_id
      - subject_name
      - batch_name
      - required  (always 1 per session instance)
    We create `classes_per_week` sessions per (batch, subject) combination where applicable.
    """
    sessions = []
    sess_counter = 0

    # We assume every batch needs all subjects listed for now.
    # If you have mapping of which subject belongs to which batch, adapt this logic.
    # For now: schedule every subject for every batch.
    for _, batch in batches_df.iterrows():
        for _, subj in subjects_df.iterrows():
            classes_week = int(subj["classes_per_week"])
            for i in range(classes_week):
                sess_counter += 1
                sessions.append({
                    "sess_id": f"S{sess_counter}",
                    "batch_id": int(batch["batch_id"]),
                    "batch_name": batch["batch_name"],
                    "batch_strength": int(batch["strength"]) if "strength" in batch else int(batch.get("capacity", 0)),
                    "subject_id": int(subj["subject_id"]),
                    "subject_name": subj["subject_name"],
                })
    return sessions


def map_specials(sessions, special_df):
    """
    Try to match special classes (by subject_name) with sessions.
    Returns dict: sess_id -> (fixed_day, fixed_slot) mapping for matched session(s).
    If multiple specials or multiple sessions for same subject, maps first available sessions.
    """
    fixed_map = {}  # sess_id -> (day, slot)
    if special_df.empty:
        return fixed_map

    # Create quick lookup of sessions by subject
    subj_to_sess = {}
    for s in sessions:
        subj_to_sess.setdefault(s["subject_name"].strip().lower(), []).append(s["sess_id"])

    # For each special class, attempt mapping
    for _, row in special_df.iterrows():
        subj = str(row["subject_name"]).strip().lower()
        fixed_day = row["fixed_day"]
        fixed_time = row["fixed_time"]
        # Interpret fixed_time to slot index by exact match
        if subj in subj_to_sess and subj_to_sess[subj]:
            sess_id = subj_to_sess[subj].pop(0)  # take one session instance
            fixed_map[sess_id] = (fixed_day, fixed_time)
    return fixed_map


def generate_timetable(use_csv=True, solver_time_limit=None):
    """
    Main entry point.
    Returns: list of assignments (dicts)
    """
    # 1) Read data
    data = read_data_from_csv() if use_csv else read_data_from_csv()  # placeholder for DB option
    batches_df = data["batches"]
    faculty_df = data["faculty"]
    rooms_df = data["rooms"]
    subjects_df = data["subjects"]
    special_df = data["special"]

    # Basic lists for variables
    sessions = build_sessions(batches_df, subjects_df)
    if len(sessions) == 0:
        raise ValueError("No sessions to schedule. Check batches/subjects CSVs.")

    # Map specials
    fixed_sessions = map_specials(sessions, special_df)

    batch_ids = sorted(batches_df["batch_id"].astype(int).tolist())
    room_ids = sorted(rooms_df["room_id"].astype(int).tolist())
    faculty_ids = sorted(faculty_df["faculty_id"].astype(int).tolist())
    days = DAYS
    slots = SLOTS

    # Quick lookup maps
    faculty_subject_map = {}  # faculty_id -> list of subjects they can teach (subject names lower)
    for _, f in faculty_df.iterrows():
        fid = int(f["faculty_id"])
        subj = str(f["subject"]).strip().lower()
        faculty_subject_map.setdefault(fid, []).append(subj)

    room_cap = {int(r["room_id"]): int(r["capacity"]) for _, r in rooms_df.iterrows()}
    batch_strength = {int(b["batch_id"]): int(b["strength"]) for _, b in batches_df.iterrows()}
    subj_classes_per_week = {int(s["subject_id"]): int(s["classes_per_week"]) for _, s in subjects_df.iterrows()}
    subj_name_map = {int(s["subject_id"]): s["subject_name"] for _, s in subjects_df.iterrows()}
    subj_name_to_id = {s["subject_name"].strip().lower(): int(s["subject_id"]) for _, s in subjects_df.iterrows()}

    # 2) Build LP problem
    prob = LpProblem("Timetable_Optimization", LpMinimize)

    # Objective: minimize total "unpreferred assignments" or simply minimize total faculty usage (as example)
    # For this baseline we'll minimize total number of assignments (which is fixed) so objective is 0.
    # But PuLP requires an objective; set to 0.
    objective = []

    # 3) Decision variables
    # x[(sess_id, room_id, day, slot, faculty_id)] = 0/1
    x = {}
    for sess in sessions:
        sid = sess["sess_id"]
        subj_name = sess["subject_name"].strip().lower()
        # Allowed faculties for this subject: those having matching subject exactly or "Computer Science" vs "Data Structures" mismatch is possible.
        # We'll allow any faculty whose declared subject string contains the subject name token OR exact match. (simple heuristic)
        allowed_faculties = []
        for fid, subjs in faculty_subject_map.items():
            for fs in subjs:
                if subj_name in fs or fs in subj_name or subj_name.split()[0] in fs:
                    allowed_faculties.append(fid)
        # Fallback: allow all faculties if none match
        if not allowed_faculties:
            allowed_faculties = faculty_ids.copy()

        for r in room_ids:
            # Quick room capacity check: if room too small, skip creating vars for that room for this session
            if room_cap.get(r, 0) < sess["batch_strength"]:
                continue
            for d in days:
                for t in slots:
                    for f in allowed_faculties:
                        var_name = f"x_{sid}_{r}_{d}_{t}_{f}"
                        x[(sid, r, d, t, f)] = LpVariable(var_name, cat=LpBinary)

    # 4) Constraints

    # 4.1 Each session must be scheduled exactly once (respect fixed sessions mapping)
    for sess in sessions:
        sid = sess["sess_id"]
        if sid in fixed_sessions:
            # Force the session to be placed at the fixed (day,slot) — but faculty & room still chosen among feasibles.
            fixed_day, fixed_time = fixed_sessions[sid]
            # Among variables for this sess, only those with (day==fixed_day and slot==fixed_time) can be 1, others must be 0
            vars_for_session = [v for k, v in x.items() if k[0] == sid]
            # If no variable exists for that exact slot (e.g., fixed slot doesn't exist in SLOTS), try to match time substring
            allowed_vars = [v for k, v in x.items() if k[0] == sid and k[2] == fixed_day and fixed_time in k[3]]
            if not allowed_vars:
                # try matching by time equality
                allowed_vars = [v for k, v in x.items() if k[0] == sid and k[2] == fixed_day and k[3] == fixed_time]
            # Set others to 0
            for k, var in x.items():
                if k[0] == sid and var not in allowed_vars:
                    prob += var == 0
            # Exact once among allowed_vars
            prob += lpSum(allowed_vars) == 1
        else:
            # normal sessions: sum over all choices == 1
            vars_for_session = [v for k, v in x.items() if k[0] == sid]
            if not vars_for_session:
                raise ValueError(f"No feasible variable for session {sid} (maybe rooms too small).")
            prob += lpSum(vars_for_session) == 1

    # 4.2 No faculty teaches more than one session at same day+slot
    for f in faculty_ids:
        for d in days:
            for t in slots:
                vars_ft = [v for k, v in x.items() if k[4] == f and k[2] == d and k[3] == t]
                if vars_ft:
                    prob += lpSum(vars_ft) <= 1

    # 4.3 No room hosts more than one session at same day+slot
    for r in room_ids:
        for d in days:
            for t in slots:
                vars_rt = [v for k, v in x.items() if k[1] == r and k[2] == d and k[3] == t]
                if vars_rt:
                    prob += lpSum(vars_rt) <= 1

    # 4.4 No batch attends more than one session at same day+slot
    for b in batch_ids:
        for d in days:
            for t in slots:
                vars_bt = [v for k, v in x.items() if any(sess["sess_id"] == k[0] and sess["batch_id"] == b for sess in sessions) and k[2] == d and k[3] == t]
                # The above comprehension is not efficient; optimize by mapping sess_id->batch_id
                # Build a mapping
    # Build sess_id -> batch mapping for faster queries
    sess_to_batch = {s["sess_id"]: s["batch_id"] for s in sessions}
    for b in batch_ids:
        for d in days:
            for t in slots:
                vars_bt = [v for k, v in x.items() if sess_to_batch.get(k[0]) == b and k[2] == d and k[3] == t]
                if vars_bt:
                    prob += lpSum(vars_bt) <= 1

    # 4.5 Faculty weekly load (hard constraint): sum of sessions assigned to faculty <= weekly_load
    # We'll compute maximum possible slots per week from faculty_df
    faculty_weekly_load = {int(r["faculty_id"]): int(r["weekly_load"]) for _, r in faculty_df.iterrows()}
    for f in faculty_ids:
        vars_f = [v for k, v in x.items() if k[4] == f]
        if vars_f:
            prob += lpSum(vars_f) <= faculty_weekly_load.get(f, len(DAYS)*len(SLOTS))

    # 4.6 Optional: you can add constraints on max classes per day for a batch or faculty
    # e.g., batch can't have more than 4 classes/day
    MAX_CLASSES_PER_DAY_BATCH = 4
    for b in batch_ids:
        for d in days:
            vars_b_d = [v for k, v in x.items() if sess_to_batch.get(k[0]) == b and k[2] == d]
            if vars_b_d:
                prob += lpSum(vars_b_d) <= MAX_CLASSES_PER_DAY_BATCH

    # 5) Objective: keep it simple — we minimize sum of variables times zero (dummy), or try to spread faculty load
    # For now objective = 0 (feasibility)
    prob += lpSum(objective)

    # 6) Solve
    solver = PULP_CBC_CMD(msg=1, timeLimit=solver_time_limit) if solver_time_limit else PULP_CBC_CMD(msg=1)
    prob.solve(solver)

    # 7) Extract solution
    assignments = []
    for k, var in x.items():
        if var.value() == 1:
            sid, room, day, slot, fid = k
            sess = next(s for s in sessions if s["sess_id"] == sid)
            assignments.append({
                "session_id": sid,
                "batch_id": sess["batch_id"],
                "batch_name": sess["batch_name"],
                "subject_id": sess["subject_id"],
                "subject_name": sess["subject_name"],
                "room_id": room,
                "day": day,
                "slot": slot,
                "faculty_id": fid,
                "faculty_name": faculty_df[faculty_df["faculty_id"] == fid]["name"].values[0] if not faculty_df[faculty_df["faculty_id"] == fid].empty else "",
            })

    # 8) Save CSV
    if assignments:
        out_df = pd.DataFrame(assignments)
        os.makedirs(os.path.dirname(OUTPUT_FILE), exist_ok=True)
        out_df.to_csv(OUTPUT_FILE, index=False)
    else:
        print("No assignments found (solver may have failed).")

    return assignments


# If run as script, run the generator and print summary
if __name__ == "__main__":
    print("Running timetable generator...")
    assignments = generate_timetable()
    print(f"Generated {len(assignments)} scheduled sessions. Output saved to {OUTPUT_FILE}")
