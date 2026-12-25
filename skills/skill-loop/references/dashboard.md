# loop.json, the input of dashboard.py

```json
{"title": "Skill loop results",
 "headline": "One sentence with the finding",
 "lede": "How it was measured, in one or two sentences.",
 "results": "results.json",
 "skills": [{
   "name": "Resource guide",
   "job": "The request, word for word, and the input.",
   "before": {"runs": ["guide-before-1", "guide-before-2"]},
   "after": {"runs": ["guide-after-2", "guide-after-3"]},
   "note": "Anything a reader must know about these numbers.",
   "changes": ["One plain sentence per change, biggest first"],
   "quality": {"before": 8, "after": 8.5, "judges": 2, "verdict": "Both picked the new one.", "quotes": ["A judge's own words, lost points too"]},
   "outputs": [{"caption": "Page 1", "before": "out/a.png", "after": "out/b.png", "shape": "wide"}],
   "rounds": [{"label": "Round 1", "run": "guide-after-1", "note": "What changed and what it did"}]
 }],
 "unproven": ["What the numbers don't cover"],
 "next": ["What the owner has to do or decide"]}
```

- `runs` are labels in the results file. The page shows the middle value, so list every run of the final version, slow ones too.
- `shape`: `wide` (side by side), `tall` (phone-shaped video or pages), `stack` (one above the other, for contact sheets).
- Outputs can be pictures, mp4 clips, or text files. Paths are relative to loop.json.
- Check each output for private data first. Everything on the page is readable by anyone it is shared with.
- Write plain, short sentences. The reader wasn't there.
- The page and its `media` folder go together. Moving one without the other breaks the pictures.
