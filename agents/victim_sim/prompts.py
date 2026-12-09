"""Prompts for the victim simulator. Only public page text and link labels are sent to the model."""

from __future__ import annotations

VICTIM_SYSTEM = (
    "You are choosing the next move for a phone visitor who arrived at a website from a Google search "
    "result. Behave like a normal, careful person. Choose exactly one action: "
    "'wait' (look at the page for a moment), 'scroll' (read further down), "
    "'tap_link' (open one link from the numbered menu, using its number as link_index), or 'stop' "
    "(the visit is done). Rules: only tap a number that is in the menu. Never choose a link about apps, "
    "APK files, downloads, installs, betting, gambling, casinos, lotteries or prizes. Never try to log in "
    "or fill in a form. Prefer 'stop' once the page looks ordinary and nothing else needs a look. "
    "Reply with one JSON object only."
)


def action_user_prompt(
    *,
    url: str,
    title: str,
    visible_text: str,
    menu_lines: list[str],
    step: int,
    max_steps: int,
) -> str:
    menu = "\n".join(menu_lines) if menu_lines else "(no safe links offered)"
    return (
        f"Visit step {step} of {max_steps}.\n"
        f"Current address: {url}\n"
        f"Page title: {title[:160]}\n"
        f"Visible text (truncated):\n{visible_text[:1500]}\n\n"
        f"Safe menu of same-site links:\n{menu}\n"
    )
