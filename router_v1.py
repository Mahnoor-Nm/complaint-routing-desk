"""Version 1 keyword router (hand-written keyword lists). Kept for comparison; the app now uses router.py (learned dictionaries)."""
import re

from category_keywords import CATEGORY_KEYWORDS


MIN_SCORE_MARGIN = 2


def calculate_scores(complaint):
    """Calculate scores without double-counting repeated or overlapping keywords."""

    complaint = complaint.lower()

    scores = {}
    matched_keywords = {}

    for category, keywords in CATEGORY_KEYWORDS.items():
        scores[category] = 0
        matched_keywords[category] = []

        matches = []

        for keyword, weight in keywords.items():
            pattern = r"(?<!\w)" + re.escape(keyword) + r"(?!\w)"

            for match in re.finditer(pattern, complaint, re.IGNORECASE):
                matches.append({
                    "keyword": keyword,
                    "weight": weight,
                    "start": match.start(),
                    "end": match.end()
                })

        # Process longer phrases first
        matches.sort(
            key=lambda item: (
                -(item["end"] - item["start"]),
                -item["weight"],
                item["start"]
            )
        )

        accepted_matches = []
        accepted_keywords = set()

        for match in matches:

            # Count each keyword at most once
            if match["keyword"] in accepted_keywords:
                continue

            # Ignore shorter phrases overlapping an accepted longer phrase
            overlaps = any(
                match["start"] < accepted["end"]
                and match["end"] > accepted["start"]
                for accepted in accepted_matches
            )

            if not overlaps:
                accepted_matches.append(match)
                accepted_keywords.add(match["keyword"])

        for match in accepted_matches:
            scores[category] += match["weight"]
            matched_keywords[category].append(match["keyword"])

    return scores, matched_keywords


def choose_category(scores, min_margin=MIN_SCORE_MARGIN):
    """Choose a category while checking ties and close scores."""

    if not scores:
        return "unassigned", None

    highest_score = max(scores.values())

    if highest_score == 0:
        return "unassigned", None

    top_categories = [
        category
        for category, score in scores.items()
        if score == highest_score
    ]

    if len(top_categories) > 1:
        return "tie", top_categories

    winner = top_categories[0]

    other_scores = [
        score
        for category, score in scores.items()
        if category != winner
    ]

    second_highest_score = max(other_scores, default=0)

    if highest_score - second_highest_score < min_margin:
        return "review", [winner]

    return "assigned", winner


def route_complaint(complaint):
    """Complete complaint-routing process."""

    if not isinstance(complaint, str) or not complaint.strip():
        return {
            "complaint": complaint,
            "status": "empty",
            "category": None,
            "scores": {},
            "matched_keywords": {}
        }

    scores, matched_keywords = calculate_scores(complaint)

    status, result = choose_category(scores)

    return {
        "complaint": complaint,
        "status": status,
        "category": result,
        "scores": scores,
        "matched_keywords": matched_keywords
    }
