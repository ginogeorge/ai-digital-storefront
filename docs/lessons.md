# Lessons from running it

- **Keep a path that doesn't need a paid API.** When image-generation credits ran out, the AI line stopped; the SVG line didn't.
- **Platform access is the slowest dependency.** API access to some platforms needs approval that can take weeks. Have a manual or bulk-upload fallback.
- **Models copy what they've seen.** A request for a "red toy race car" produced a famous movie car on every card. Review images as a set, and reject look-alikes before building.
- **Approve in batches.** Approving a week of drafts or posts at once keeps a human in control without becoming the bottleneck.
- **Write the rules down as code.** Listing rules in a lint script can be re-run across the whole shop at any time; rules in someone's head can't.
- **Don't trust a green tick.** A scheduled run that reports success can still have written nothing. Check the rows and files it was supposed to produce.
