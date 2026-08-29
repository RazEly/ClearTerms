"""The seed corpus: who exists, what they posted, and what they said to whom.

Pure data — no I/O, no HTTP, no timestamps. ``seed.py`` turns this into a
chronological event stream and drives it through the API.

Authors are named by their index into ``USERS`` so the corpus stays readable
and cannot drift out of sync with the user list.

Image slots are named by kind (see ``seed_images.KINDS``); the driver renders
each kind once, uploads it, and hands the attachment id to whatever claims it.
"""

from dataclasses import dataclass, field, replace

# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SeedUser:
    email: str
    # Categories this user unchecks in their preference checklist. Everything
    # absent from a user's preferences defaults to enabled, so an empty tuple
    # means "cares about all six".
    disabled_categories: tuple[str, ...] = ()


# Order matters: every author reference below is an index into this list.
USERS: list[SeedUser] = [
    SeedUser("maya.kessler@example.com"),
    SeedUser("daniel.perez@example.com", ("unilateral_changes",)),
    SeedUser("amit.shalev@example.com", ("termination", "liability")),
    SeedUser("rina.wolfe@example.com"),
    SeedUser("jonas.brandt@example.com", ("arbitration",)),
]


# ---------------------------------------------------------------------------
# Forum
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SeedComment:
    author: int
    body: str
    # Indices into USERS of people who liked / disliked this comment. Self-votes
    # are dropped by the driver rather than being an error here.
    likes: tuple[int, ...] = ()
    dislikes: tuple[int, ...] = ()
    image: str | None = None


@dataclass(frozen=True)
class SeedPost:
    author: int
    title: str
    body: str
    is_anonymous: bool = False
    image: str | None = None
    likes: tuple[int, ...] = ()
    dislikes: tuple[int, ...] = ()
    comments: tuple[SeedComment, ...] = field(default_factory=tuple)


POSTS: list[SeedPost] = [
    SeedPost(
        author=0,
        title="Dropbox quietly widened its content licence last month",
        body=(
            "Ran the new terms through ClearTerms and Content Licensing jumped from "
            "standard to aggressive. The clause now covers 'derivative works' and "
            "'promotional use' with no time limit, where the old one was scoped to "
            "storage and delivery.\n\n"
            "Screenshot of the breakdown below. The old wording is still in the "
            "Wayback Machine if anyone wants to diff it properly."
        ),
        image="clause_card",
        likes=(1, 2, 3, 4, 6, 7),
        dislikes=(5,),
        comments=(
            SeedComment(
                author=3,
                body=(
                    "Diffed it. You're right — 'and to publicly display such content "
                    "in connection with the Services' was added in the same revision. "
                    "That's the promotional carve-out."
                ),
                likes=(0, 1, 4, 7),
            ),
            SeedComment(
                author=5,
                body=(
                    "Playing devil's advocate: every storage provider needs a display "
                    "licence to render your own files back to you in a browser. The "
                    "wording is broad but the intent is probably mundane."
                ),
                likes=(2, 6),
                dislikes=(0, 3, 4),
            ),
            SeedComment(
                author=0,
                body=(
                    "Sure, but a rendering licence doesn't need 'promotional'. That "
                    "word is doing work no CDN needs it to do."
                ),
                likes=(1, 3, 4, 7),
            ),
            SeedComment(
                author=6,
                body="Anyone checked whether the mobile app terms match the web ones?",
            ),
        ),
    ),
    SeedPost(
        author=2,
        title="Arbitration clauses: which services still let you opt out?",
        body=(
            "Starting a list. Most arbitration clauses have a 30-day opt-out window "
            "buried in the last paragraph, and almost nobody uses it because nobody "
            "reads that far.\n\n"
            "Confirmed opt-out available: Samsung, Sony, Grubhub (mail only, no email).\n"
            "No opt-out found: Uber, TikTok, most airlines.\n\n"
            "Add what you find and I'll keep the list updated."
        ),
        likes=(0, 1, 3, 4, 5, 6, 7),
        comments=(
            SeedComment(
                author=4,
                body=(
                    "Add Discord — 30 days, email to arbitration-opt-out@. I did it "
                    "last year and got a confirmation back within a week."
                ),
                likes=(0, 2, 3, 7),
            ),
            SeedComment(
                author=7,
                body=(
                    "The mail-only ones are the tell. If the opt-out has to be a "
                    "physical letter, they are counting on the friction."
                ),
                likes=(0, 1, 2, 3, 4, 6),
            ),
            SeedComment(
                author=1,
                body="Pinned this thread in my bookmarks. Useful.",
                likes=(2,),
            ),
        ),
    ),
    SeedPost(
        author=4,
        title="Why does the same document give me 👍 and my friend 👎?",
        body=(
            "We both analyzed the same privacy policy and got opposite verdicts. "
            "Took me a while to realise the analysis is identical — it's the "
            "checklist that differs. She has Data Collection enabled, I don't.\n\n"
            "Once I re-enabled it the old analysis flipped to thumbs-down "
            "retroactively, without re-running anything. That's a nice design."
        ),
        image="preferences_panel",
        likes=(0, 2, 3, 5, 6),
        comments=(
            SeedComment(
                author=0,
                body=(
                    "Yes — one analysis per document, cached by a hash of the "
                    "normalized text. Your checklist is applied at read time. That's "
                    "why changing preferences is instant."
                ),
                likes=(2, 3, 4, 5, 7),
            ),
            SeedComment(
                author=6,
                body=(
                    "Took me embarrassingly long to figure out the same thing. Maybe "
                    "the verdict could show which categories drove it?"
                ),
                likes=(1, 4),
            ),
            SeedComment(
                author=3,
                body="It does, in the detail view. Click through from history.",
                likes=(6,),
            ),
        ),
    ),
    SeedPost(
        author=6,
        title="Category scores across 40 popular sites — the data",
        body=(
            "Analyzed the top 40 sites I use and tallied how often each category "
            "came back aggressive. Arbitration and Data Collection dominate; "
            "Exit Terms is the sleeper — a third of them auto-renew with a "
            "cancellation path that is deliberately worse than the signup path.\n\n"
            "Chart below. Raw numbers in the comments if anyone wants them."
        ),
        image="score_chart",
        likes=(0, 1, 2, 3, 4, 5, 7),
        comments=(
            SeedComment(
                author=1,
                body=(
                    "This matches what I'd expect. Arbitration is boilerplate now — "
                    "one firm writes it and it propagates through every startup's "
                    "terms template."
                ),
                likes=(0, 2, 6),
            ),
            SeedComment(
                author=7,
                body="Would love this as a monthly re-run to see drift over time.",
                likes=(0, 3, 4, 6),
            ),
            SeedComment(
                author=6,
                body=(
                    "Raw counts: data_collection 27, arbitration 24, termination 13, "
                    "unilateral_changes 11, content_licensing 9, liability 8."
                ),
                likes=(0, 1, 3, 7),
            ),
            SeedComment(
                author=2,
                body="Liability lower than I expected, honestly.",
            ),
        ),
    ),
    SeedPost(
        author=1,
        title="The extension didn't detect terms on a signup page",
        body=(
            "Signup form has an 'I agree to the Terms' checkbox, but the link points "
            "at a different subdomain, so the same-origin check skips it. Analyzing "
            "the full page instead works but the verdict is noise — it's scoring the "
            "signup form, not the terms.\n\n"
            "Is cross-subdomain something you'd consider allowing?"
        ),
        likes=(0, 3, 4, 7),
        comments=(
            SeedComment(
                author=0,
                body=(
                    "Same-origin is deliberate — following an arbitrary link from a "
                    "page you're on is a request forgery shape. Registrable-domain "
                    "matching (terms.example.com from www.example.com) would be safe "
                    "and would cover your case."
                ),
                likes=(1, 2, 3, 4, 7),
            ),
            SeedComment(
                author=1,
                body="That'd solve it. It's the same company either way.",
                likes=(0,),
            ),
            SeedComment(
                author=5,
                body=(
                    "Careful — registrable domain via the public suffix list, not "
                    "just string suffix matching. Otherwise evil-example.com matches "
                    "example.com."
                ),
                likes=(0, 1, 3, 4, 6, 7),
            ),
        ),
    ),
    SeedPost(
        author=3,
        title="Reading the fine print on a gym contract, 2026 edition",
        body=(
            "Not a website, but I pasted my gym's membership agreement in anyway. "
            "Exit Terms came back aggressive and it was right: cancellation requires "
            "written notice 60 days before the renewal date, delivered in person.\n\n"
            "The analysis quoted the exact sentence, which made the conversation at "
            "the front desk much shorter."
        ),
        likes=(0, 2, 4, 5, 6, 7),
        comments=(
            SeedComment(
                author=7,
                body="'Delivered in person' in 2026 is almost impressive.",
                likes=(0, 2, 3, 4, 5, 6),
            ),
            SeedComment(
                author=4,
                body=(
                    "The verbatim quoting is the part I trust. If it can't point at "
                    "the sentence, it doesn't get to make the claim."
                ),
                likes=(0, 3, 6),
            ),
        ),
    ),
    SeedPost(
        author=7,
        title="Feature request: diff two versions of the same terms",
        body=(
            "Half of what gets posted here is 'they changed X'. Since documents are "
            "already cached by content hash, two hashes for the same URL is exactly "
            "the signal that something changed.\n\n"
            "A per-category before/after would make change-tracking a first-class "
            "feature instead of something we do by hand in this forum."
        ),
        likes=(0, 1, 2, 3, 4, 5, 6),
        comments=(
            SeedComment(
                author=0,
                body=(
                    "The history table already keys on document, and documents carry "
                    "the URL, so grouping by URL is mostly a query. The interesting "
                    "part is deciding what counts as the 'same' document when the URL "
                    "changes too."
                ),
                likes=(1, 3, 7),
            ),
            SeedComment(
                author=2,
                body="+1. This is the feature I'd actually use weekly.",
                likes=(4, 7),
            ),
        ),
    ),
    SeedPost(
        author=5,
        title="A defence of boilerplate liability clauses",
        body=(
            "Unpopular view: 'we are not liable for indirect or consequential "
            "damages' is not predatory, it's how every commercial contract in every "
            "industry has worked for a century. Flagging it as aggressive on a free "
            "service trains people to ignore the flag.\n\n"
            "The signal that matters is the unusual clause, not the universal one."
        ),
        likes=(1, 2, 6),
        dislikes=(0, 3, 4),
        comments=(
            SeedComment(
                author=0,
                body=(
                    "Agree on the principle, and that's why the scale has a middle. "
                    "Standard boilerplate scores 1, not 2. Aggressive is reserved for "
                    "caps below what you paid or carve-outs for their own negligence."
                ),
                likes=(1, 2, 3, 4, 5, 6, 7),
            ),
            SeedComment(
                author=5,
                body="Fair. I'd misread the scale as binary. Withdrawn.",
                likes=(0, 3, 4, 7),
            ),
            SeedComment(
                author=4,
                body="This is the most civil disagreement I've seen on a forum in years.",
                likes=(0, 1, 2, 3, 5, 6, 7),
            ),
        ),
    ),
    SeedPost(
        author=0,
        title="Employer made us accept a new device policy — is this normal?",
        body=(
            "Posting anonymously for obvious reasons. New BYOD policy claims the "
            "right to remote-wipe a personal phone and to 'inspect any data stored "
            "on enrolled devices'.\n\n"
            "Analyzed the PDF: Data Collection and Accountability both aggressive. "
            "Am I overreacting, or is this as broad as it reads?"
        ),
        is_anonymous=True,
        likes=(1, 2, 3, 4, 6, 7),
        comments=(
            SeedComment(
                author=2,
                body=(
                    "Not overreacting. Wipe-the-whole-device is the old approach; "
                    "current MDM can wipe only the work container. Asking for the "
                    "broad version in 2026 is a choice."
                ),
                likes=(0, 3, 4, 7),
            ),
            SeedComment(
                author=0,
                body=(
                    "That's useful, thank you. 'Work container only' is language I "
                    "can actually take to HR."
                ),
                likes=(2, 3, 7),
            ),
            SeedComment(
                author=7,
                body="Get it in writing before you enrol, not after.",
                likes=(0, 2, 3, 4),
            ),
        ),
    ),
    SeedPost(
        author=3,
        title="Smart TV terms are the worst I have ever scored",
        body=(
            "Five out of six categories aggressive. Automatic content recognition "
            "on by default, data shared with unnamed 'measurement partners', "
            "arbitration with no opt-out, and the terms can change without notice.\n\n"
            "Attached the report. This is a television."
        ),
        image="report_screenshot",
        likes=(0, 1, 2, 4, 5, 6, 7),
        comments=(
            SeedComment(
                author=6,
                body=(
                    "ACR is the one people don't know about. It fingerprints whatever "
                    "is on screen, including from HDMI inputs. Your console is in scope."
                ),
                likes=(0, 1, 2, 3, 4, 5, 7),
            ),
            SeedComment(
                author=1,
                body="Never connecting a TV to wifi again. Streaming box only.",
                likes=(0, 3, 7),
            ),
            SeedComment(
                author=5,
                body="Does the box's terms score any better though?",
                likes=(2, 6),
            ),
            SeedComment(
                author=3,
                body="Marginally. Four out of six. I'll post it separately.",
                likes=(5,),
            ),
        ),
    ),
    SeedPost(
        author=2,
        title="How the analysis avoids making things up",
        body=(
            "Worth knowing if you're wondering whether to trust the output: every "
            "finding has to quote verbatim text from the source document. Anything "
            "the model asserts without a quote that actually appears in the document "
            "is discarded before the score is stored.\n\n"
            "It means the tool under-reports rather than over-reports, which is the "
            "right direction to fail in."
        ),
        likes=(0, 1, 3, 4, 5, 6, 7),
        comments=(
            SeedComment(
                author=4,
                body=(
                    "This should be on the front page. 'It can't claim what it can't "
                    "quote' is the whole reason I use it."
                ),
                likes=(0, 1, 2, 3, 5, 6, 7),
            ),
            SeedComment(
                author=0,
                body=(
                    "Downside: a clause spread across three paragraphs sometimes gets "
                    "missed because no single quote carries it. Known trade-off."
                ),
                likes=(2, 4, 6),
            ),
        ),
    ),
    SeedPost(
        author=6,
        title="Analysis took four minutes — is that expected?",
        body=(
            "Pasted a long document during what I assume was a busy period. It sat "
            "in the queue a while, then came back fine. Second time I analyzed the "
            "same text it was instant.\n\n"
            "Guessing that's the cache. Just checking the wait is normal and not "
            "something being stuck."
        ),
        likes=(1, 4),
        comments=(
            SeedComment(
                author=0,
                body=(
                    "Normal. Requests go through a bounded priority queue — your "
                    "first job outranks someone else's second, with an ageing term so "
                    "a stream of new arrivals can't starve you. The instant second run "
                    "is the cache: same normalized text, same hash, no model call."
                ),
                likes=(1, 2, 3, 4, 5, 6, 7),
            ),
            SeedComment(
                author=6,
                body="Makes sense. Might be worth showing a queue position while waiting.",
                likes=(1, 3, 4, 7),
            ),
        ),
    ),
    SeedPost(
        author=4,
        title="Anyone else keep a personal 'do not sign' list?",
        body=(
            "Posting this one anonymously. I keep a note of services I walked away "
            "from purely on terms — three so far this year, two of them things I "
            "genuinely wanted to use.\n\n"
            "Curious whether anyone else actually changes behaviour based on this, "
            "or whether we all read the verdict and click accept anyway."
        ),
        is_anonymous=True,
        likes=(0, 1, 2, 3, 5, 7),
        comments=(
            SeedComment(
                author=7,
                body=(
                    "I have walked away twice. Both times a competitor had the same "
                    "product and terms that scored a 1 across the board."
                ),
                likes=(0, 1, 2, 4),
            ),
            SeedComment(
                author=1,
                body=(
                    "Honestly? I read it, wince, and accept. But I at least know what "
                    "I agreed to, which is more than before."
                ),
                likes=(0, 2, 3, 4, 5, 6, 7),
            ),
            SeedComment(
                author=4,
                body=(
                    "That's the realistic answer and it's fine. Informed consent is "
                    "the goal, not abstinence."
                ),
                likes=(1, 2, 7),
            ),
        ),
    ),
    SeedPost(
        author=7,
        title="Terms that got better — a thread for good news",
        body=(
            "Every thread here is about things getting worse, so: my bank dropped "
            "its arbitration clause entirely in the last revision, and the new "
            "version scores 1 across all six categories.\n\n"
            "Post anything that improved. I would like this thread to be long."
        ),
        image="verdict_card",
        likes=(0, 1, 2, 3, 4, 5, 6),
        comments=(
            SeedComment(
                author=3,
                body=(
                    "My ISP removed the unilateral-changes clause after a regulator "
                    "leaned on them. Score went from 2 to 1."
                ),
                likes=(0, 1, 2, 4, 7),
            ),
            SeedComment(
                author=0,
                body="Adding one: a photo host narrowed its licence to 'as necessary to "
                "operate the service'. That is what the clause should have said all along.",
                likes=(1, 3, 4, 5, 7),
            ),
            SeedComment(
                author=5,
                body="Good thread. Genuinely did not expect it to have entries.",
                likes=(0, 3, 7),
            ),
        ),
    ),
]


# ---------------------------------------------------------------------------
# Direct messages
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SeedMessage:
    # Which side of the pair is speaking: 0 = the thread's first participant,
    # 1 = the second. Kept relative so a thread can be re-pointed at a
    # different pair without rewriting every line.
    speaker: int
    body: str
    image: str | None = None


@dataclass(frozen=True)
class SeedThread:
    # Indices into USERS. The first participant opens the thread.
    participants: tuple[int, int]
    messages: tuple[SeedMessage, ...]
    # Leave the tail of the thread unread for the *recipient* of the last
    # message, so the inbox badge and the bell have something to show.
    leave_unread: bool = False


THREADS: list[SeedThread] = [
    SeedThread(
        participants=(3, 0),
        messages=(
            SeedMessage(0, "Your Dropbox post — do you still have the old wording saved?"),
            SeedMessage(1, "I do. Wayback snapshot from March. Sending the relevant paragraph."),
            SeedMessage(1, "", image="clause_card"),
            SeedMessage(0, "That's the one. 'Promotional' really was not in there."),
            SeedMessage(1, "Nope. Added in the same revision as the derivative-works line."),
            SeedMessage(0, "Mind if I quote both of these in a follow-up post?"),
            SeedMessage(1, "Go ahead. Credit the Wayback snapshot rather than me."),
        ),
    ),
    SeedThread(
        participants=(2, 4),
        messages=(
            SeedMessage(0, "Adding Discord to the opt-out list — was the confirmation automated?"),
            SeedMessage(1, "Looked hand-written, actually. Took six days."),
            SeedMessage(0, "Six days is fine. Mail-only ones take three weeks."),
            SeedMessage(1, "Do you want the exact address for the list?"),
            SeedMessage(0, "Please. I'll add it tonight."),
        ),
        leave_unread=True,
    ),
    SeedThread(
        participants=(6, 1),
        messages=(
            SeedMessage(0, "You mentioned a terms template that propagates — do you have a source?"),
            SeedMessage(1, "Two of the big startup-law firms publish theirs. Same arbitration paragraph, word for word."),
            SeedMessage(0, "That would explain the clustering in my data."),
            SeedMessage(1, "It's most of the story. The interesting outliers are the ones who wrote their own."),
            SeedMessage(0, "Chart of the clustering, if it's useful:"),
            SeedMessage(0, "", image="score_chart"),
            SeedMessage(1, "Very. Can I use it in a talk next month?"),
        ),
    ),
    SeedThread(
        participants=(5, 0),
        messages=(
            SeedMessage(0, "Thanks for the correction on the liability scale — I'd genuinely misread it."),
            SeedMessage(1, "It reads as binary in the summary view. That's on the UI, not on you."),
            SeedMessage(0, "Still, I posted a strong opinion off a wrong premise."),
            SeedMessage(1, "And then withdrew it in public, which is rarer. No harm done."),
        ),
    ),
    SeedThread(
        participants=(7, 3),
        messages=(
            SeedMessage(0, "Do you want to co-write the diff feature request properly? Yours is the strongest use case."),
            SeedMessage(1, "Yes. I have about a year of TV and ISP terms saved."),
            SeedMessage(0, "That's exactly the corpus that would make the case."),
            SeedMessage(1, "I'll pull the dates together this week."),
            SeedMessage(0, "No rush. Better to file it once, properly."),
        ),
        leave_unread=True,
    ),
    SeedThread(
        participants=(1, 0),
        messages=(
            SeedMessage(0, "The public-suffix point in my extension thread — was that a real risk or theoretical?"),
            SeedMessage(1, "Real. Naive suffix matching lets evil-example.com claim to be example.com."),
            SeedMessage(0, "So registrable domain via the PSL, not string matching."),
            SeedMessage(1, "Right. It's a small library and it's the difference between safe and not."),
            SeedMessage(0, "Understood. I'll say so in the issue."),
        ),
    ),
]


def _keep_active_users_only() -> None:
    """Keep every reference in the local seed corpus within ``USERS``.

    The Compose cold seed intentionally creates no more accounts than the
    public signup limiter permits from one container IP.  Retain the portion
    of the richer fixture authored by those five users and remove votes,
    comments, and conversations belonging to inactive fixture users.
    """

    active_count = len(USERS)

    def active(index: int) -> bool:
        return 0 <= index < active_count

    POSTS[:] = [
        replace(
            post,
            likes=tuple(index for index in post.likes if active(index)),
            dislikes=tuple(index for index in post.dislikes if active(index)),
            comments=tuple(
                replace(
                    comment,
                    likes=tuple(index for index in comment.likes if active(index)),
                    dislikes=tuple(
                        index for index in comment.dislikes if active(index)
                    ),
                )
                for comment in post.comments
                if active(comment.author)
            ),
        )
        for post in POSTS
        if active(post.author)
    ]
    THREADS[:] = [
        thread for thread in THREADS if all(active(index) for index in thread.participants)
    ]


_keep_active_users_only()
