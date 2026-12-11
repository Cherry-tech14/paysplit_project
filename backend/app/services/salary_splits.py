from datetime import date, timedelta

from ..database import transaction
from ..models.transaction import split_id_for_cycle
from ..validation import AppError, major_units, timestamp
from . import notification_service, split_engine


PENDING_JOBS = """
    SELECT job.* FROM salary_split_jobs AS job
    WHERE NOT EXISTS (
        SELECT 1 FROM transactions AS entry
        WHERE entry.user_id = job.user_id AND entry.type = 'split' AND entry.split_cycle = job.cycle
    )
"""


def enqueue(db, uid, cycle, reference, amount_minor):
    """Keep the first confirmed salary for the cycle in the pay-in transaction."""
    created = db.execute(
        """INSERT INTO salary_split_jobs(user_id, cycle, reference, amount_minor) VALUES (?, ?, ?, ?)
           ON CONFLICT(user_id, cycle) DO NOTHING""",
        (uid, cycle, reference, amount_minor),
    ).rowcount
    if created:
        notification_service.record(db, uid, "salary-queued-" + reference, "Salary split queued",
                                    f"Your salary payment for {cycle} is confirmed and queued for splitting.")
    return db.execute(
        "SELECT * FROM salary_split_jobs WHERE user_id = ? AND cycle = ?", (uid, cycle)
    ).fetchone()


def run_job(db, settings, job):
    uid, cycle = job["user_id"], job["cycle"]
    split_id = split_id_for_cycle(db, uid, cycle)
    if not split_id:
        try:
            split_id = split_engine.run(db, settings, uid, job["amount_minor"], cycle, source="scheduled")["splitId"]
        except AppError as error:
            # A concurrent confirmation or a manual run may have completed the cycle.
            with transaction(db):
                split_id = split_id_for_cycle(db, uid, cycle)
                if not split_id:
                    db.execute(
                        "UPDATE salary_split_jobs SET last_error = ? WHERE user_id = ? AND cycle = ?",
                        (str(error), uid, cycle),
                    )
                    if error.code == "insufficient_funds":
                        notification_service.record(db, uid, "salary-insufficient-" + job["reference"],
                                                    "Salary split waiting for funds", str(error))
                    return {"status": "pending", "cycle": cycle, "message": str(error)}
    return {"status": "completed", "cycle": cycle, "splitId": split_id}


def run_pending(db, settings):
    jobs = db.execute(PENDING_JOBS + " ORDER BY job.cycle, job.user_id").fetchall()
    completed = sum(run_job(db, settings, job)["status"] == "completed" for job in jobs)
    return {"completed": completed, "pending": len(jobs) - completed}


def upcoming(db, uid):
    job = db.execute(PENDING_JOBS + " AND job.user_id = ? ORDER BY job.cycle LIMIT 1", (uid,)).fetchone()
    if job:
        return {"cycle": job["cycle"], "status": "pending", "amount": major_units(job["amount_minor"]),
                "message": job["last_error"]}
    month = date.fromisoformat(timestamp()[:7] + "-01")
    while split_id_for_cycle(db, uid, month.isoformat()[:7]):
        month = (month + timedelta(days=32)).replace(day=1)
    return {"cycle": month.isoformat()[:7], "status": "awaiting_salary"}
