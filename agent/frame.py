"""What the frame gives to a power that is in its own file (ADR-0040): the only functions of r2agent.py that it calls.

r2agent.py fills these names in when it starts (provide). With them, a power reads and writes its thread, answers the
person of that thread and submits an effect to them; whether a mail approves it is for the frame to say.
"""

NAMES = (
    'open_thread',      # (m, power): the thread of a new mail
    'join',             # (st, m): the mail joins the thread
    'load_thread', 'save_thread',
    'journal',          # (st, kind, **data): what happened, for the operator and for a session started again
    'tell_later',       # (st, text): a fact that Claude is told with the next message
    'quoted',           # (text): a text given to Claude among the facts, which cannot pass for one of them
    'mail_body',        # (st, origin, folder, text): a mail as Claude reads it
    'reply',            # (st, body): a mail to the person of the thread
    'alert_admin',      # (subject, body, key): a mail to the admin
    'send_offer',       # (st, kind, what, text): an effect, submitted to the person
    'approved',         # (st, m): does this mail approve the offer of its thread? (yes or no, why)
    'apply_offer',      # (st): applies the approved offer
    'judge',            # (text, facts, question, schema): the isolated judge, on the person's own words
)


def provide(**functions):
    if set(functions) != set(NAMES):
        raise TypeError(f'frame: {", ".join(sorted(set(functions) ^ set(NAMES)))}')
    globals().update(functions)
