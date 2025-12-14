"""
engine/optimizer_v2.py

Hybrid timetable optimizer:
- Try HARD model first (strict constraints).
- If infeasible, build SOFT model (relax some constraints with penalties) and solve.
- Reads CSV files from backend/data/
- Writes generated_timetable_v2.csv into backend/data/

Dependencies: pulp, pandas
pip install pulp pandas
"""

import os
import re
import pandas as pd
from pulp import (
    LpProblem,
    LpVariable,
    LpMinimize,
    LpBinary,
    lpSum,
    PULP_CBC_CMD,
    LpStatus,
    LpInteger
)

# ---------- CONFIG ----------
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "backend", "data")
OUTPUT_FILE = os.path.join(DATA_DIR, "generated_timetable_v2.csv")

# Days and slots — expanded a bit
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
SLOTS = [
    "08:00-09:00",
    "09:00-10:00",
    "10:00-11:00",
    "11:00-12:00",
    "13:00-14:00",
    "14:00-15:00",
    "15:00-16:00",
]

# Penalties used in soft model
PENALTY_UNASSIGNED = 1000   # very high — avoid leaving a session unscheduled
PENALTY_FACULTY_MISMATCH = 50
PENALTY_FACULTY_OVERLOAD = 10

# --------------------------------

def sanitize_name(s: str) -> str:
    """Sanitize string to use in variable names (remove spaces, colons, special chars)."""
    return re.sub(r'[^0-9a-zA-Z_]+', '_', str(s))

def read_csvs(data_dir=DATA_DIR):
    def p(n): return os.path.join(data_dir, n)
    batches = pd.read_csv(p("batches.csv"))
    faculty = pd.read_csv(p("faculty.csv"))
    rooms = pd.read_csv(p("rooms.csv"))
    subjects = pd.read_csv(p("subjects.csv"))
    special = pd.read_csv(p("special_classes.csv")) if os.path.exists(p("special_classes.csv")) else pd.DataFrame(columns=["class_id","subject_name","fixed_day","fixed_time"])
    return batches, faculty, rooms, subjects, special

def build_sessions(batches_df, subjects_df, mapping_batch_subject=None):
    """
    Build sessions to schedule.
    If mapping_batch_subject is None: assume every subject for every batch.
    Otherwise mapping_batch_subject is dict batch_id -> list of subject_ids to schedule.
    """
    sessions = []
    sid = 0
    for _, b in batches_df.iterrows():
        b_id = int(b["batch_id"])
        b_name = b["batch_name"]
        strength = int(b["strength"])
        # Determine which subjects to schedule for this batch
        if mapping_batch_subject and b_id in mapping_batch_subject:
            subj_rows = subjects_df[subjects_df["subject_id"].isin(mapping_batch_subject[b_id])]
        else:
            subj_rows = subjects_df
        for _, s in subj_rows.iterrows():
            classes_week = int(s["classes_per_week"])
            for _ in range(classes_week):
                sid += 1
                sessions.append({
                    "sess_id": f"S{sid}",
                    "batch_id": b_id,
                    "batch_name": b_name,
                    "batch_strength": strength,
                    "subject_id": int(s["subject_id"]),
                    "subject_name": s["subject_name"].strip()
                })
    return sessions

def faculty_subject_mapping(faculty_df, subjects_df):
    """
    Build strict mapping (faculty_id -> set of subject_name_lower) based on declared subject strings.
    Returns (mapping, subj_to_fac) where subj_to_fac maps subject_name_lower -> list of faculty_ids.
    """
    mapping = {}
    for _, f in faculty_df.iterrows():
        fid = int(f["faculty_id"])
        declared = str(f["subject"]).strip().lower()
        mapping[fid] = set([declared])

    subj_to_fac = {}
    for _, s in subjects_df.iterrows():
        subj_name = str(s["subject_name"]).strip().lower()
        possible = []
        for fid, subjset in mapping.items():
            for declared in subjset:
                if subj_name == declared or subj_name in declared or declared in subj_name:
                    possible.append(fid)
                    break
        subj_to_fac[subj_name] = possible
    return mapping, subj_to_fac

def room_type_allowed(subject_name, room_type):
    """
    If subject looks like a lab (contains 'lab' or 'practical' in name), require room_type == 'Lab'
    Otherwise allow Classroom and Seminar Hall
    """
    name = subject_name.strip().lower()
    if "lab" in name or "practical" in name or "laboratory" in name:
        return room_type.strip().lower() == "lab"
    return room_type.strip().lower() in ("classroom", "seminar hall", "seminar_hall", "seminarhall", "class")

def build_hard_problem(sessions, batches_df, faculty_df, rooms_df, subjects_df, special_df):
    """
    Build strict model. Return (problem, x_vars).
    If infeasible, the caller will discard and build soft model.
    """
    prob = LpProblem("Timetable_Hard", LpMinimize)
    # objective placeholder (0)
    prob += 0

    batch_ids = sorted(batches_df["batch_id"].astype(int).tolist())
    room_ids = sorted(rooms_df["room_id"].astype(int).tolist())
    faculty_ids = sorted(faculty_df["faculty_id"].astype(int).tolist())
    days = DAYS
    slots = SLOTS

    # quick lookups
    room_cap = {int(r["room_id"]): int(r["capacity"]) for _, r in rooms_df.iterrows()}
    room_type = {int(r["room_id"]): str(r["type"]) for _, r in rooms_df.iterrows()}
    faculty_weekly_load = {int(r["faculty_id"]): int(r["weekly_load"]) for _, r in faculty_df.iterrows()}
    sess_to_batch = {s["sess_id"]: s["batch_id"] for s in sessions}

    # mapping faculty-subject (strict)
    _, subj_to_fac = faculty_subject_mapping(faculty_df, subjects_df)

    # map specials: sess_id -> (day, slot) for those sessions that match subject
    fixed_map = {}
    if not special_df.empty:
        subj_lookup = {}
        for s in sessions:
            subj_lookup.setdefault(s["subject_name"].strip().lower(), []).append(s["sess_id"])
        for _, row in special_df.iterrows():
            subj = str(row["subject_name"]).strip().lower()
            day = row["fixed_day"]
            time = row["fixed_time"]
            if subj in subj_lookup and subj_lookup[subj]:
                fixed_sess = subj_lookup[subj].pop(0)
                fixed_map[fixed_sess] = (day, time)

    # Decision variables
    x = {}  # (sess, room, day, slot, fac) -> var
    for s in sessions:
        sid = s["sess_id"]
        subj = s["subject_name"].strip().lower()
        allowed_fac = subj_to_fac.get(subj, [])
        # For hard model, if no faculty strictly matches, we will make problem infeasible later
        for r in room_ids:
            # room type check
            if not room_type_allowed(s["subject_name"], room_type[r]):
                continue
            # capacity
            if room_cap[r] < s["batch_strength"]:
                continue
            for d in days:
                for t in slots:
                    for f in allowed_fac:
                        var_name = sanitize_name(f"x_{sid}_{r}_{d}_{t}_{f}")
                        var = LpVariable(var_name, cat=LpBinary)
                        x[(sid, r, d, t, f)] = var

    # Constraint: each session exactly once (respect fixed_map)
    for s in sessions:
        sid = s["sess_id"]
        vars_all = [v for k, v in x.items() if k[0] == sid]
        if sid in fixed_map:
            fday, ftime = fixed_map[sid]
            allowed_vars = [v for k, v in x.items() if k[0] == sid and k[2] == fday and ftime in k[3]]
            if not allowed_vars:
                # PuLP cannot accept a bare False; add a valid impossible constraint
                dummy = LpVariable(sanitize_name(f"force_dummy_{sid}"), lowBound=0, upBound=0, cat=LpInteger)
                prob += (dummy >= 1), sanitize_name(f"force_infeasible_{sid}")
            else:
                # set others to 0
                for k, v in x.items():
                    if k[0] == sid and v not in allowed_vars:
                        prob += v == 0
                prob += lpSum(allowed_vars) == 1
        else:
            if not vars_all:
                dummy = LpVariable(sanitize_name(f"force_dummy_{sid}"), lowBound=0, upBound=0, cat=LpInteger)
                prob += (dummy >= 1), sanitize_name(f"force_infeasible_{sid}")
            else:
                prob += lpSum(vars_all) == 1

    # No double booking for faculty/room/batch
    # faculty
    for f in faculty_ids:
        for d in days:
            for t in slots:
                vars_ft = [v for k, v in x.items() if k[4] == f and k[2] == d and k[3] == t]
                if vars_ft:
                    prob += lpSum(vars_ft) <= 1
    # room
    for r in room_ids:
        for d in days:
            for t in slots:
                vars_rt = [v for k, v in x.items() if k[1] == r and k[2] == d and k[3] == t]
                if vars_rt:
                    prob += lpSum(vars_rt) <= 1
    # batch
    for b in batch_ids:
        for d in days:
            for t in slots:
                vars_bt = [v for k, v in x.items() if sess_to_batch.get(k[0]) == b and k[2] == d and k[3] == t]
                if vars_bt:
                    prob += lpSum(vars_bt) <= 1

    # faculty weekly load hard
    for f in faculty_ids:
        vars_f = [v for k, v in x.items() if k[4] == f]
        if vars_f:
            prob += lpSum(vars_f) <= faculty_weekly_load.get(f, len(days)*len(slots))

    return prob, x

def extract_solution(x_vars, sessions, faculty_df):
    assignments = []
    for k, var in x_vars.items():
        try:
            val = var.value()
        except Exception:
            val = None
        if val == 1:
            sid, room, day, slot, fid = k
            s = next(s for s in sessions if s["sess_id"] == sid)
            fname = faculty_df[faculty_df["faculty_id"] == fid]["name"].values[0] if not faculty_df[faculty_df["faculty_id"] == fid].empty else ""
            assignments.append({
                "session_id": sid,
                "batch_id": s["batch_id"],
                "batch_name": s["batch_name"],
                "subject_id": s["subject_id"],
                "subject_name": s["subject_name"],
                "room_id": room,
                "day": day,
                "slot": slot,
                "faculty_id": fid,
                "faculty_name": fname
            })
    return assignments

def build_soft_problem_from_hard(sessions, batches_df, faculty_df, rooms_df, subjects_df, special_df):
    """
    Build relaxed problem: allow unassigned sessions (u_s), allow faculty mismatch (mismatch vars),
    allow faculty overload (overload variables). Minimize weighted sum of penalties.
    """
    prob = LpProblem("Timetable_Soft", LpMinimize)

    batch_ids = sorted(batches_df["batch_id"].astype(int).tolist())
    room_ids = sorted(rooms_df["room_id"].astype(int).tolist())
    faculty_ids = sorted(faculty_df["faculty_id"].astype(int).tolist())
    days = DAYS
    slots = SLOTS

    room_cap = {int(r["room_id"]): int(r["capacity"]) for _, r in rooms_df.iterrows()}
    room_type = {int(r["room_id"]): str(r["type"]) for _, r in rooms_df.iterrows()}
    faculty_weekly_load = {int(r["faculty_id"]): int(r["weekly_load"]) for _, r in faculty_df.iterrows()}
    sess_to_batch = {s["sess_id"]: s["batch_id"] for s in sessions}

    # strict mapping info used to add penalty when mismatch
    _, subj_to_fac_strict = faculty_subject_mapping(faculty_df, subjects_df)

    # Decision variables: create placements considering room-type and capacity (more permissive on faculty)
    x = {}
    for s in sessions:
        sid = s["sess_id"]
        subj_name = s["subject_name"].strip().lower()
        for r in room_ids:
            if room_cap[r] < s["batch_strength"]:
                continue
            # enforce room-type for labs strictly here as well
            if not room_type_allowed(s["subject_name"], room_type[r]):
                continue
            for d in days:
                for t in slots:
                    for f in faculty_ids:
                        var_name = sanitize_name(f"x_{sid}_{r}_{d}_{t}_{f}")
                        x[(sid, r, d, t, f)] = LpVariable(var_name, cat=LpBinary)

    # Slack/unassigned variable per session
    u = {s["sess_id"]: LpVariable(sanitize_name(f"unassigned_{s['sess_id']}"), lowBound=0, upBound=1, cat=LpBinary) for s in sessions}

    # Faculty mismatch indicator (1 if assigned faculty not in strict allowed list for that subject)
    mismatch = {}
    for k in x.keys():
        sid, _, _, _, f = k
        mname = sanitize_name(f"mismatch_{sid}_{k[1]}_{k[2]}_{k[3]}_{f}")
        mismatch[k] = LpVariable(mname, cat=LpBinary)

    # Faculty overload (non-negative integer var) for each faculty representing overload count beyond weekly_load
    overload = {f: LpVariable(sanitize_name(f"overload_{f}"), lowBound=0, cat=LpInteger) for f in faculty_ids}

    # Constraints: each session either assigned exactly once OR unassigned (u_s =1)
    for s in sessions:
        sid = s["sess_id"]
        vars_all = [v for k, v in x.items() if k[0] == sid]
        prob += lpSum(vars_all) + u[sid] == 1

    # No double-booking: faculty/room/batch at same day/time
    for f in faculty_ids:
        for d in days:
            for t in slots:
                vars_ft = [v for k, v in x.items() if k[4] == f and k[2] == d and k[3] == t]
                if vars_ft:
                    prob += lpSum(vars_ft) <= 1
    for r in room_ids:
        for d in days:
            for t in slots:
                vars_rt = [v for k, v in x.items() if k[1] == r and k[2] == d and k[3] == t]
                if vars_rt:
                    prob += lpSum(vars_rt) <= 1
    for b in batch_ids:
        for d in days:
            for t in slots:
                vars_bt = [v for k, v in x.items() if sess_to_batch.get(k[0]) == b and k[2] == d and k[3] == t]
                if vars_bt:
                    prob += lpSum(vars_bt) <= 1

    # Faculty weekly load as soft: sum assigned <= weekly_load + overload
    for f in faculty_ids:
        vars_f = [v for k, v in x.items() if k[4] == f]
        prob += lpSum(vars_f) <= faculty_weekly_load.get(f, len(days)*len(slots)) + overload[f]

    # Link mismatch indicator: mismatch >= x if f not in strict allowed list; if allowed then mismatch == 0
    for k, var in x.items():
        sid, _, _, _, f = k
        subj = next(s for s in sessions if s["sess_id"] == sid)["subject_name"].strip().lower()
        allowed = subj_to_fac_strict.get(subj, [])
        if f in allowed:
            # mismatch must be 0
            prob += mismatch[k] == 0
        else:
            # mismatch >= var (if var=1, mismatch can be 1; mismatch penalized)
            prob += mismatch[k] >= var

    # Special classes: try to enforce day/slot if possible (softly — by limiting placements)
    if not special_df.empty:
        subj_lookup = {}
        for s in sessions:
            subj_lookup.setdefault(s["subject_name"].strip().lower(), []).append(s["sess_id"])
        for _, row in special_df.iterrows():
            subj = str(row["subject_name"]).strip().lower()
            day = row["fixed_day"]
            time = row["fixed_time"]
            if subj in subj_lookup and subj_lookup[subj]:
                sid = subj_lookup[subj].pop(0)
                # For this sid, disallow placements that don't match day and time
                for k, v in list(x.items()):
                    if k[0] == sid and not (k[2] == day and time in k[3]):
                        prob += v == 0

    # Objective: minimize penalties
    obj_terms = []
    for sid, var in u.items():
        obj_terms.append(PENALTY_UNASSIGNED * var)
    for k, mvar in mismatch.items():
        obj_terms.append(PENALTY_FACULTY_MISMATCH * mvar)
    for f, ovar in overload.items():
        obj_terms.append(PENALTY_FACULTY_OVERLOAD * ovar)

    prob += lpSum(obj_terms)
    return prob, x, u

def save_assignments(assignments, out_file=OUTPUT_FILE):
    if not assignments:
        print("No assignments to save.")
        return
    df = pd.DataFrame(assignments)
    os.makedirs(os.path.dirname(out_file), exist_ok=True)
    df.to_csv(out_file, index=False)
    print(f"Saved {len(assignments)} assignments to {out_file}")

def run_hybrid_solver(time_limit=None):
    batches_df, faculty_df, rooms_df, subjects_df, special_df = read_csvs()
    sessions = build_sessions(batches_df, subjects_df)

    # First: HARD model
    hard_prob, hard_x = build_hard_problem(sessions, batches_df, faculty_df, rooms_df, subjects_df, special_df)
    print("Solving HARD model...")
    solver = PULP_CBC_CMD(msg=1, timeLimit=time_limit) if time_limit else PULP_CBC_CMD(msg=1)
    hard_prob.solve(solver)
    print("HARD status:", LpStatus[hard_prob.status])

    if LpStatus[hard_prob.status] in ("Optimal", "Feasible"):
        assignments = extract_solution(hard_x, sessions, faculty_df)
        save_assignments(assignments)
        return {"mode": "HARD", "assignments": assignments}

    # HARD infeasible -> build SOFT
    print("HARD model infeasible — building SOFT model (relaxing constraints)...")
    soft_prob, soft_x, soft_u = build_soft_problem_from_hard(sessions, batches_df, faculty_df, rooms_df, subjects_df, special_df)
    print("Solving SOFT model...")
    soft_prob.solve(solver)
    print("SOFT status:", LpStatus[soft_prob.status])

    # Extract assignments from soft_x (variables with value 1)
    assignments = []
    for k, v in soft_x.items():
        try:
            val = v.value()
        except Exception:
            val = None
        if val == 1:
            sid, room, day, slot, fid = k
            s = next(s for s in sessions if s["sess_id"] == sid)
            fname = faculty_df[faculty_df["faculty_id"] == fid]["name"].values[0] if not faculty_df[faculty_df["faculty_id"] == fid].empty else ""
            assignments.append({
                "session_id": sid,
                "batch_id": s["batch_id"],
                "batch_name": s["batch_name"],
                "subject_id": s["subject_id"],
                "subject_name": s["subject_name"],
                "room_id": room,
                "day": day,
                "slot": slot,
                "faculty_id": fid,
                "faculty_name": fname
            })

    save_assignments(assignments)
    return {"mode": "SOFT", "assignments": assignments}

if __name__ == "__main__":
    print("Running hybrid timetable optimizer (v2)...")
    result = run_hybrid_solver()
    print(f"Mode used: {result['mode']}. Total assignments: {len(result['assignments'])}")
