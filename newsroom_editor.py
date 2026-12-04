import re

import newsroom


INSTRUCTIONS = """
You are the editor of BashNation Sports Network.

Select the most important supplied stories.

All headlines and factual statements have been
written and verified by our statistics engine.

Return a JSON object with two fields:

headline:
Exactly one supplied headline placeholder.

narrative:
Between one and three different supplied story
placeholders, separated by blank lines.

Choose stories that complement each other.
Avoid repeating the same achievement unnecessarily.

Prioritize new lead changes, comebacks, strong
individual performances and final results.

Prefer recent stories for ongoing battle updates.

Include the battle status when useful.

Never write your own factual claims, numbers,
player names, headlines or transitions.

Use only the supplied placeholders.

Previous commentary is provided for editorial
context. Do not treat it as current evidence.
"""


def prepare(war, kind, clan_tag, since_order=0):

    stories = newsroom.discover(
        war, kind, clan_tag
    )

    eligible = [
        story for story in stories
        if story["evidence"].get(
            "order", since_order + 1
        ) > since_order
    ]

    candidates = sorted(
        eligible,
        key=lambda s: (
            -s["priority"],
            -s["evidence"].get("order", 0)
        )
    )[:8]

    status = next(
        (
            s for s in eligible
            if s["category"] == "battle_status"
        ),
        None
    )

    if status and status not in candidates:
        candidates.append(status)

    if not candidates:
        raise ValueError("No verified editorial stories.")

    tokens = {}
    choices = []

    for index, story in enumerate(candidates, 1):

        headline = f"[[HEADLINE_{index}]]"
        narrative = f"[[STORY_{index}]]"

        tokens[headline] = story["headline"]
        tokens[narrative] = story["narrative"]

        choices.append({
            "category": story["category"],
            "priority": story["priority"],
            "headline_placeholder": headline,
            "story_placeholder": narrative,
            "headline": story["headline"],
            "verified_statement": story["narrative"]
        })

    return {
        "war_type": kind,
        "state": war["state"],
        "editorial_choices": choices
    }, tokens


def validate(result, tokens):

    headline = result["headline"].strip()

    if not re.fullmatch(
        r"\[\[HEADLINE_\d+\]\]", headline
    ):
        raise ValueError("Unverified headline.")

    if headline not in tokens:
        raise ValueError("Unknown headline.")

    narrative = result["narrative"].strip()

    selected = re.findall(
        r"\[\[STORY_\d+\]\]", narrative
    )

    remainder = re.sub(
        r"\[\[STORY_\d+\]\]", "", narrative
    ).strip()

    if remainder:
        raise ValueError("Unverified editorial prose.")

    if not 1 <= len(selected) <= 3:
        raise ValueError("Invalid story count.")

    if len(set(selected)) != len(selected):
        raise ValueError("Duplicate editorial stories.")

    if any(token not in tokens for token in selected):
        raise ValueError("Unknown editorial story.")

    matching_story = headline.replace(
        "HEADLINE_", "STORY_"
    )

    if matching_story not in selected:
        raise ValueError("Headline and stories disagree.")

    return {
        "headline": headline,
        "narrative": "\n\n".join(selected)
    }
