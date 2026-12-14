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

## WikiCFP

Source: <http://www.wikicfp.com>. Used for: deadline dates (abstract
registration, submission and notification) that ccf-deadlines and the
venue's own pages leave missing or estimated. Each such date is an
`editions[].deadlines` entry with `basis: wikicfp`, and its `source_url` is
the WikiCFP event page it was read from (see `docs/data-sources/wikicfp.md`).
Only dates and event page addresses are used; no call-for-papers text is
copied.

WikiCFP's content is licensed under the Creative Commons
Attribution-ShareAlike 3.0 license (CC BY-SA 3.0,
<https://creativecommons.org/licenses/by-sa/3.0/>), as its terms of use state
(<http://www.wikicfp.com/cfp/terms.jsp>). The deadline data published from
this repository is therefore licensed CC BY-SA 3.0, with credit to WikiCFP
(see decision 6 in `docs/adr/0001-data-sources-and-licensing.md`).

## Lucide icons

Source: <https://lucide.dev> (version 0.525.0's license file). Used for: the
icons in `site/icons.js` and `site/index.html`. Its license:

```text
ISC License

Copyright (c) for portions of Lucide are held by Cole Bemis 2013-2022 as part of Feather (MIT). All other copyright (c) for Lucide are held by Lucide Contributors 2022.

Permission to use, copy, modify, and/or distribute this software for any
purpose with or without fee is hereby granted, provided that the above
copyright notice and this permission notice appear in all copies.

THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES
WITH REGARD TO THIS SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF
MERCHANTABILITY AND FITNESS. IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR
ANY SPECIAL, DIRECT, INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES
WHATSOEVER RESULTING FROM LOSS OF USE, DATA OR PROFITS, WHETHER IN AN
ACTION OF CONTRACT, NEGLIGENCE OR OTHER TORTIOUS ACTION, ARISING OUT OF
OR IN CONNECTION WITH THE USE OR PERFORMANCE OF THIS SOFTWARE.
```

## Inter typeface

Source: <https://github.com/rsms/inter>. Used for: the site's text, served
from `site/fonts/` (regular and semibold). Licensed under the SIL Open Font
License 1.1; the full license ships beside the fonts as `site/fonts/OFL.txt`.

## research-os design tokens

`site/tokens.css` is copied unedited from the research-os design guide
(`design/web/tokens.css`, generated from its `tokens.json` v0.1.0), the
project author's own design system.
