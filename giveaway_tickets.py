"""Stable numbered ranges derived from the existing frozen pool; no new eligibility logic."""
import secrets
TICKETS_PER_PLAYER = 67

def bounds(index):
    return index*TICKETS_PER_PLAYER+1, (index+1)*TICKETS_PER_PLAYER

def select(frozen, pool, randbelow=secrets.randbelow):
    """Uniform over all tickets of current allowable participants; no renumbering on redraw."""
    ordered = [row["player_tag"] for row in frozen]
    if not pool or len(set(ordered)) != len(ordered):
        raise ValueError("Invalid frozen ticket pool")
    indexes = {tag:i for i,tag in enumerate(ordered)}
    if len({row["player_tag"] for row in pool}) != len(pool):
        raise ValueError("Duplicate participant")
    for row in pool:
        row["ticket_start"], row["ticket_end"] = bounds(indexes[row["player_tag"]])
    pool.sort(key=lambda row:row["ticket_start"])
    # One uniform integer over the full *available* ticket range. If a player left,
    # the draw skips their original block without changing anyone else's numbers.
    rank = randbelow(len(pool)*TICKETS_PER_PLAYER)
    if type(rank) is not int or not 0 <= rank < len(pool)*TICKETS_PER_PLAYER:
        raise ValueError("Invalid random ticket rank")
    block, offset = divmod(rank,TICKETS_PER_PLAYER)
    winner = pool[block]
    winner["winning_number"] = winner["ticket_start"] + offset
    return winner
