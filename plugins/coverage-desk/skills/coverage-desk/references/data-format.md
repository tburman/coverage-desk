# Data format and column rules

## coverage.json (from read_coverage.py)

| Key | What it holds |
|---|---|
| `name` | The spreadsheet's file name |
| `rows` | One object per article, in file order, at most 1,500 |
| `cols` | Extra columns the desk can sort by, at most 8 |
| `total` | Articles found, before the 1,500 limit |
| `dup` | Articles dropped because another sheet already had them |
| `check` | What was read and left out (the printed report comes from this) |
| `to_judge` | Unrated articles grouped by wording: `id`, `headline`, `summary`, `rows` (positions in `rows`) |

Each article. Empty values are left out, except `c`:

| Key | Meaning | Limit |
|---|---|---|
| `t` | Headline | 240 characters |
| `o` | Outlet; from the web address if the file has none | 60 |
| `d` | Date as `YYYY-MM-DD` | |
| `u` | Link, http or https only | 600 |
| `s` | Rating from the file: `neg`, `neu` or `pos` | |
| `g` | Claude's rating, added by `build_desk.py`, only where `s` is missing | |
| `r` | Reach, a whole number | |
| `x` | Summary | 240 |
| `c` | Values for `cols`, same order | 60 each |
| `at` | Sheet row it came from; not put in the page | |

`build_desk.py --shots` adds `p`, the article's place in the packed pictures, or `w`, why it has none.

`build_desk.py` also gives each article an `id` made from its headline, outlet, date and link. The saved arrangement uses it, so a rebuilt desk keeps clippings where the user put them.

## Finding the columns

1. The heading row is looked for in the first 30 rows, because reports often start with a title. Rows holding numbers, dates or links are marked down: headings are words.
2. Columns are matched by heading: Headline or Title, Outlet, Publication or Source, Date or Published, Sentiment or Tone, Reach, Circulation, Impressions or AVE, URL or Link, Summary or Snippet. A user's `--column` choice always wins.
3. Anything still missing is looked for by contents, and the report says so:
   - **Date**: cells that are dates, or bare numbers that sit together like Excel dates do.
   - **Outlet**: cells that are names of news outlets or match the links' web addresses. Columns of people, cities or media types are not taken.
   - **Sentiment**: cells that are sentiment words. **Link**: cells that are web addresses.
4. A headline that is only a web address is replaced by what it points to, such as "Instagram reel by Autocar India", and the address becomes the link. A row holding a single short word or phrase is a section title, not an article.
5. A headline is never guessed. Without one the script lists the columns and exits with code 3.

A sheet is read if it has a headline column and at least one other known column. Others are listed as skipped. The same article on two sheets is kept once. Repeats within one sheet are kept, and counted in the report.

## Reading values

- **Dates**: Excel dates and serials, `03/04/2026`, `2026-04-03`, `3 Apr 2026`, `Apr 3, 2026`. If any date in the column has a day above 12, that settles the order. Otherwise day first.
- **Reach**: `1.2M`, `45k`, `2,50,000`, `3 lakh`, `1.5 crore`, plain numbers.
- **Sentiment**: words (including favourable, critical, mixed, balanced), or a numeric scale: -1 to 1, 0 to 1, 1 to 5, 1 to 10 or 0 to 100. Other words, such as "Informative", are reported and left for Claude.
- **Links**: the cell itself, a link behind the link cell or headline, or a `HYPERLINK` formula.

## Sort options

Sentiment is always offered. Date, outlet and reach appear when the file has them. Any other column with 2 to 25 repeating values, filled in for at least 40% of articles, appears by its own name.

## Screenshots

`capture_shots.py` fills a folder with one 1000 by 750 picture per link, named from the link, and `log.json`: each link with `""` if captured, otherwise the reason. The same link used twice is opened once. Only public web addresses are opened. When adverts push the headline down, the page is scrolled to bring it into view.

`build_desk.py` packs them 24 to a sheet, as JPEGs inside the page. Pictures are 480 pixels wide on desks of up to about 300 links and get smaller above that, so 900 clippings still drag smoothly and the page stays under the artifact size limit.

## The saved desk

One private document per person, `data/users/<id>/layout`:

| Key | Meaning |
|---|---|
| `piles` | Piles: `name`, `ids` in the order they were added, and `auto: true` while the desk's own name ("Pile 1") is in use |
| `sel` | Ids selected right now |
| `out` | Ids the user removed from the desk |
| `by` | The sort in use |
| `pos` | Hand-made positions: x, y, tilt, stacking order |
| `tray`, `gone`, `pane`, `size` | What the desk needs to lay itself out the same way again |

A clipping belongs to one pile at most. `pull_pile.py` reads this document; don't edit it by hand.
