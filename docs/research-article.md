# What a research note must have

[繁體中文](research-article.zh-TW.md). For our own notes under `articles/`, for doing someone else's study again, and for community
submissions later.

1. **Key points**, under the title: what was done, what came out, what it does not show, and what is next. Three or four short lines a
   newcomer can follow. The first sentence of the summary carries the limit.
2. **Limits**, plainly: how many runs, what changed besides the thing looked at, what was not checked.
3. **Raw data**: the files the numbers come from, so a reader can count them again.
4. **Rules written beforehand**: how it will be run and judged, fixed before the first result, with time and hash. What was changed
   afterwards is said, with the reason.
5. **Do it again** (`#reproduce`): what is needed (tools, versions, models, what we measured of requests or tokens, no price estimates),
   commands that can be copied from an empty folder, what comes out and which of our numbers it answers to, what will differ, and what
   cannot be done. One level: *worked out again completely*, *done the same way, results differ*, or *only partly*.

`caimander hub build` refuses an article without `reproduce` (SPEC section 15.6). Nothing private: no local paths, accounts or usage limits.
