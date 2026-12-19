# Changelog

Versions follow [semantic versioning](https://semver.org). Entries marked **Breaking**
need action when upgrading.

## 0.8.1 (2026-12-19)

### Fixed
- Video block: "Or a video file" opened a media window that listed images only, so an
  uploaded video could not be chosen. It now lists videos.

## 0.8.0 (2026-12-19)

### Added
- Video block: a YouTube or Vimeo video from its address, or a video file from the media
  library. Nothing is loaded from YouTube or Vimeo until the visitor presses play, unless
  "Use YouTube's own preview image" is switched on.
- Accordion / FAQ block: questions that open to show their answers. Add Accordion items by
  hand, or fill it from two columns of a data table.
- Call to action block: a coloured panel with a heading, text and one or two buttons.
- Data list: a "Show dates as" setting (15 December 2026, 15 Dec 2026, December 15, 2026,
  15/12/2026 or 2026-12-15). In templates, `{{ row.date|dateformat('long') }}` takes the
  same style names.

### Changed
- Data lists now write dates out as "15 December 2026" instead of "2026-12-15". Choose
  "2026-12-15" under "Show dates as" to keep the old form.

## 0.7.0 (2026-12-15)

### Added
- Social icons in the header and footer: switch them on in the Header or Footer screen and
  enter the profile addresses once; both places share them. Each place has its own icon
  style, colour and size. Standard headers and footers are updated the first time either
  screen is saved. A header or footer edited as code needs `{{ site.header.social }}` or
  `{{ site.footer.social }}` added where the icons should appear; the screen says so.

## 0.6.0 (2026-12-15)

### Added
- Social links block: icons that link to the organisation's profiles (Facebook, Instagram,
  X, LinkedIn, YouTube, TikTok, Bluesky, Mastodon, Threads, WhatsApp, Pinterest, GitHub)
  and an email address. Icons can be plain, in a circle or in a rounded square, with or
  without names.
- Share buttons block: lets visitors share the page they are reading on Facebook, X,
  LinkedIn, Bluesky, Threads or WhatsApp, send it by email, or copy its link. No code from
  the networks is loaded, so visitors are not tracked. With a site address in Settings
  the links work without JavaScript.

## 0.5.0 (2026-12-15)

### Added
- "Formatted text" column type for data tables: headings, lists, links and images, written
  in a full editor that opens from the grid. Use it on a row's page with a Rich text block
  containing, for example, `{{ row.description }}`. Plain text put into such a column
  (from a CSV file, or a former Long text column) becomes paragraphs.
- Data list: a "Slideshow" display that shows one row at a time (image, title, the chosen
  columns and a "Read more" link) and moves on by itself, with arrows and dots. Use it with
  sort and limit for, say, the five latest news items.
- The text editor has an image button that inserts an image from the media library. This
  also applies to the Rich text block.

## 0.4.0 (2026-12-14)

### Added
- Data list cards: a "Card image shape" setting (wide, square, portrait, round, or the whole
  image uncropped), so photos of people are not cut off.
- "Image gallery" column type for data tables: several images per row, edited in the grid.
  In CSV files the names are separated by commas.
- Gallery block: a grid of images that open large when clicked. It shows hand-picked images,
  or a row's gallery column on a page bound to a data table.
- Data list: "Filter buttons for visitors", which lets visitors narrow cards, lists and
  tables to one value of a column (for example a project category).
- Data list cards use the first image of a gallery column when the row has no image column.

## 0.3.0 (2026-12-14)

### Added
- Hero block: optional background image, with a setting to darken it so the text stays readable.

### Changed
- `install.sh` says so when setup options are given on a machine that is already set up,
  instead of ignoring them silently.

## 0.2.0 (2026-12-14)

### Added
- `granitecms` command: `setup`, `upgrade`, `backup`, `restore`, `doctor`, `serve`, and
  `adopt` for moving a single-folder installation to the standard layout.
- `install.sh`, which installs or updates the program and runs setup.
- Standard layout: settings in `/etc/granitecms/granitecms.env`, data in `/var/lib/granitecms`.
- SQLite as the default database for new installations.
- Isolated (sandboxed) site preview with signed preview addresses.
- Sign-in throttling, security headers, HTTPS-aware cookies, SVG cleaning on upload.
- Header and Footer screens, Google Fonts picker, automatic export on publish.

### Changed
- **Breaking:** migrations moved into the package. Use `granitecms db upgrade`
  (or `granitecms upgrade`) instead of `flask db upgrade` with `FLASK_APP=wsgi`.
- **Breaking:** the service refuses to start while `SECRET_KEY` is an example value.
- Passwords need at least 10 characters. Existing passwords keep working.
- Changing a password or deactivating an account ends that account's other sessions.

## 0.1.0

First internal version.
