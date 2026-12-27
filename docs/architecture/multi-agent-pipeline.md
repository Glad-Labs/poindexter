# The content pipeline

**Last Updated:** 2026-12-26

How Poindexter turns a topic into an article that is ready for you to approve.

There are no separate "agents". The pipeline is a fixed series of small steps,
and each step that needs a language model reads its own model setting. So the
model that writes a draft is not the one that reviews it.

## How a run starts

1. A row is added to `pipeline_tasks` with status `pending`. It comes from topic
   discovery, `poindexter tasks create`, or `POST /api/tasks`.
2. A Prefect flow (`services/flows/content_generation.py`) looks for pending
   tasks every two minutes and claims one.
3. The task's `template_slug` says which pipeline to run. Articles use
   `canonical_blog`.
4. `TemplateRunner` loads that pipeline from the `pipeline_templates` table and
   runs it. Progress is saved after every step.

## The steps

`canonical_blog` has 49 steps, in this order:

| Block          | Steps | What happens                                                                                                                                                                                                                                                        |
| -------------- | ----- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Verify**     | 1     | Confirm the task exists.                                                                                                                                                                                                                                            |
| **Write**      | 13    | Research the topic and write the draft. Write a title and check it isn't already taken. Find contradictions and fix them. Repair links and citations, add affiliate links (off by default), give the draft a quick rule-based score, and check that its links work. |
| **Images**     | 5     | Decide what to illustrate, generate the images, place them, make the featured image, then describe each image from what it actually shows.                                                                                                                          |
| **Check**      | 18    | 17 quality checks, then one step that combines them into a decision. See below.                                                                                                                                                                                     |
| **Rewrite**    | 1     | Runs only when the checks ask for a revision.                                                                                                                                                                                                                       |
| **SEO**        | 1     | Search title, description and keywords.                                                                                                                                                                                                                             |
| **Media plan** | 4     | Podcast script, video scenes and shot list. Podcasts and videos are rendered later, by a separate pipeline.                                                                                                                                                         |
| **Finish**     | 6     | Save the article as `awaiting_approval`, draft the social posts, and decide whether it may publish without you.                                                                                                                                                     |

`services/canonical_blog_spec.py` is the definition. If this page and that file
disagree, the file is right.

## The quality checks

Some checks are fixed rules and some ask a model. Together they look for invented
people, quotes, numbers and sources; dead links; sections that contradict each
other; titles the article doesn't deliver; images that don't match the text; and
articles too close to one already published.

Each check has a row in the `qa_gates` table. The row says whether the check runs
and whether failing it can reject the draft or is only advice. See
[QA gates](./services/qa_gates_db.md), and
[Anti-hallucination](./anti-hallucination.md) for every check in detail.

After the checks, one of three things happens:

- **Approved:** the run continues.
- **Fixable:** the draft goes back for one revision and all the checks run again,
  up to `qa_rewrite_max_attempts` times (default 2). A fabrication is never treated as
  fixable.
- **Failed:** with `qa_flag_instead_of_reject` on (the default), the draft still
  reaches you, marked with what failed. With it off, the draft is rejected and
  the run stops.

`poindexter tasks qa <task>` shows what each check said.

## Where you come in

- **Approving the article.** Every article waits at `awaiting_approval`. Use
  `poindexter tasks approve <task>` or `poindexter tasks reject <task>`.
- **Automatic publishing** is off by default (`auto_publish_threshold` is `0`).
- **Two optional stops** inside the run, both off by default: `draft_gate`, after the
  draft, and `preview_gate`, at the end. At `preview_gate` you can also send only the images
  or only the text back to be redone, with `poindexter pipeline regen`.

## The other pipelines

| Pipeline           | Steps | What it makes                                                 |
| ------------------ | ----- | ------------------------------------------------------------- |
| `dev_diary`        | 8     | A post about recent work on your own code. No quality checks. |
| `media_pipeline`   | 10    | The videos and thumbnails for a finished article              |
| `podcast_pipeline` | 4     | The podcast episode for a finished article                    |
| `news_short`       | 14    | A short video about one news story, with no article           |
| `image_rebuild`    | 8     | New images for a draft that is waiting for approval           |
| `seo_refresh`      | 4     | A better search title and description for a published article |

You can also describe a pipeline in the operator console's chat, and Poindexter
builds one from the same steps. Those are saved as `plan_*` rows in the same table.

## See also

- [Template runner](./services/template_runner.md): how a pipeline is run and resumed
- [Extending Poindexter](../operations/extending-poindexter.md): add a step
- [Architecture overview](./overview.md)
