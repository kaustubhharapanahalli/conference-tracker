# Third-party notices

Data in this repository derived from the projects below is used under their
licenses. Each notice is reproduced as the license requires.

## ccf-deadlines

Source: <https://github.com/ccfddl/ccf-deadlines>. Used for: each venue's
latest edition link (`editions[].url` whose `source_url` points into this
repository), and the deadlines of those editions (`editions[].deadlines`; see
`docs/data-sources/deadlines.md`), past editions with their places, and the
counts of submitted and accepted papers (`editions[].acceptance`, whose
`via_url` points into this repository; see `docs/data-sources/history.md`).
Rankings recorded there are not used.

```text
MIT License

Copyright (c) 2021 CCFDDL

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Wikidata

Source: <https://www.wikidata.org>. Used for: each venue's series website
(`homepage` whose `source_url` is a Wikidata item). Structured data in Wikidata
is released under Creative Commons CC0 1.0
(<https://www.wikidata.org/wiki/Wikidata:Licensing>); no notice is required,
and the source is credited here anyway.
