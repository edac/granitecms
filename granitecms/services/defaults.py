"""Built-in CSS for block types and the content of the default theme."""

DEFAULT_TOKENS = [
    {"name": "color-primary", "label": "Primary", "type": "color", "value": "#1f4fd8"},
    {"name": "color-primary-contrast", "label": "Text on primary", "type": "color", "value": "#ffffff"},
    {"name": "color-accent", "label": "Accent", "type": "color", "value": "#0f766e"},
    {"name": "color-bg", "label": "Page background", "type": "color", "value": "#ffffff"},
    {"name": "color-surface", "label": "Surface", "type": "color", "value": "#f4f6f9"},
    {"name": "color-text", "label": "Text", "type": "color", "value": "#1c2230"},
    {"name": "color-muted", "label": "Muted text", "type": "color", "value": "#5b6475"},
    {"name": "color-border", "label": "Border", "type": "color", "value": "#dde2ea"},
    {"name": "font-body", "label": "Body font", "type": "font",
     "value": "system-ui, -apple-system, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif"},
    {"name": "font-heading", "label": "Heading font", "type": "font",
     "value": "system-ui, -apple-system, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif"},
    {"name": "font-mono", "label": "Monospace font", "type": "font",
     "value": "ui-monospace, 'SF Mono', Menlo, Consolas, monospace"},
    {"name": "font-size-base", "label": "Base font size", "type": "size", "value": "17px"},
    {"name": "line-height", "label": "Line height", "type": "text", "value": "1.65"},
    {"name": "heading-weight", "label": "Heading weight", "type": "text", "value": "700"},
    {"name": "radius", "label": "Corner radius", "type": "size", "value": "10px"},
    {"name": "container", "label": "Container width", "type": "size", "value": "1120px"},
    {"name": "space", "label": "Spacing unit", "type": "size", "value": "1rem"},
]

# Always emitted before theme stylesheets so every block type has sane styling
# in any theme. Everything reads theme tokens and can be overridden.
CORE_CSS = """
/* GraniteCMS core block styles */
*,*::before,*::after{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--color-bg,#fff);color:var(--color-text,#1c2230);font-family:var(--font-body,system-ui,sans-serif);font-size:var(--font-size-base,17px);line-height:var(--line-height,1.65)}
img{max-width:100%;height:auto;display:block}
a{color:var(--color-primary,#1f4fd8)}
h1,h2,h3,h4,h5,h6{font-family:var(--font-heading,inherit);font-weight:var(--heading-weight,700);line-height:1.2;margin:0 0 .6em;text-wrap:balance}
h1{font-size:clamp(2rem,4.5vw,3.1rem);letter-spacing:-.02em}
h2{font-size:clamp(1.55rem,3vw,2.1rem);letter-spacing:-.01em}
h3{font-size:1.3rem}h4{font-size:1.1rem}
p,ul,ol,blockquote,figure,table{margin:0 0 1.1em}
code,pre{font-family:var(--font-mono,monospace);font-size:.92em}
.g-container{width:100%;max-width:var(--container,1120px);margin-inline:auto;padding-inline:calc(var(--space,1rem)*1.25)}
.g-w-narrow{max-width:720px}.g-w-wide{max-width:1360px}.g-w-full{max-width:none}
.g-align-left{text-align:left}.g-align-center{text-align:center}.g-align-right{text-align:right}
.g-section{background-repeat:no-repeat}
.g-pad-none{padding-block:0}.g-pad-s{padding-block:calc(var(--space,1rem)*1.5)}.g-pad-m{padding-block:calc(var(--space,1rem)*3)}.g-pad-l{padding-block:calc(var(--space,1rem)*4.5)}.g-pad-xl{padding-block:calc(var(--space,1rem)*7)}
.g-section>.g-container>:last-child,.g-group>:last-child,.g-col>:last-child,.g-richtext>:last-child,.g-card-body>:last-child{margin-bottom:0}
.g-columns{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));margin-bottom:1.1em}
.g-cols-3{grid-template-columns:repeat(3,minmax(0,1fr))}.g-cols-4{grid-template-columns:repeat(4,minmax(0,1fr))}
.g-cols-1-2{grid-template-columns:1fr 2fr}.g-cols-2-1{grid-template-columns:2fr 1fr}
.g-gap-s{gap:calc(var(--space,1rem)*.75)}.g-gap-m{gap:calc(var(--space,1rem)*1.5)}.g-gap-l{gap:calc(var(--space,1rem)*3)}
.g-valign-start{align-items:start}.g-valign-center{align-items:center}.g-valign-end{align-items:end}.g-valign-stretch{align-items:stretch}
.g-valign-stretch>.g-col>*{height:100%}
.g-col{min-width:0}
@media (max-width:860px){.g-cols-3,.g-cols-4{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media (max-width:640px){.g-columns{grid-template-columns:minmax(0,1fr)!important}}
.g-group{margin-bottom:1.1em}
.g-group-card{background:var(--color-surface,#f4f6f9);border-radius:var(--radius,10px)}
.g-group-outline{border:1px solid var(--color-border,#dde2ea);border-radius:var(--radius,10px)}
.g-box-s{padding:calc(var(--space,1rem)*.75)}.g-box-m{padding:calc(var(--space,1rem)*1.5)}.g-box-l{padding:calc(var(--space,1rem)*2.25)}.g-box-xl{padding:calc(var(--space,1rem)*3.5)}
.g-divider{border:0;margin:0}
.g-divider-line{border-top:1px solid var(--color-border,#dde2ea)}
.g-divider-s{margin-block:calc(var(--space,1rem)*.75)}.g-divider-m{margin-block:calc(var(--space,1rem)*1.75)}.g-divider-l{margin-block:calc(var(--space,1rem)*3.5)}
.g-image{margin-inline:0}
.g-image img{display:inline-block}
.g-image-full img{width:100%}.g-image-small img{width:240px}.g-image-medium img{width:520px}
.g-rounded img{border-radius:var(--radius,10px)}
.g-image figcaption{font-size:.88em;color:var(--color-muted,#5b6475);margin-top:.5em}
.g-button-wrap{margin-bottom:1.1em}
.g-button{display:inline-block;padding:.7em 1.3em;border-radius:var(--radius,10px);font-weight:600;text-decoration:none;border:1.5px solid transparent;line-height:1.2;transition:filter .15s,background-color .15s}
.g-button-primary{background:var(--color-primary,#1f4fd8);color:var(--color-primary-contrast,#fff)}
.g-button-primary:hover{filter:brightness(1.1)}
.g-button-secondary{background:var(--color-surface,#f4f6f9);color:var(--color-text,#1c2230);border-color:var(--color-border,#dde2ea)}
.g-button-outline{border-color:currentColor;color:inherit}
.g-button-outline:hover,.g-button-secondary:hover{background:color-mix(in srgb,currentColor 8%,transparent)}
.g-button-link{padding-inline:0;color:var(--color-primary,#1f4fd8)}
.g-hero{padding-block:calc(var(--space,1rem)*5.5);background:var(--color-surface,#f4f6f9)}
.g-hero-inner{display:grid;gap:calc(var(--space,1rem)*3);align-items:center}
.g-hero-with-image .g-hero-inner{grid-template-columns:1.1fr 1fr}
.g-hero-center{text-align:center}.g-hero-center .g-hero-copy{max-width:760px;margin-inline:auto}
.g-hero-media img{width:100%;border-radius:var(--radius,10px)}
.g-eyebrow{text-transform:uppercase;letter-spacing:.09em;font-size:.8em;font-weight:700;color:var(--color-accent,#0f766e);margin-bottom:.8em}
.g-lead{font-size:1.2em;color:var(--color-muted,#5b6475);max-width:60ch}
.g-hero[style*="color:"] .g-lead{color:inherit;opacity:.85}
.g-hero-center .g-lead{margin-inline:auto}
.g-hero-bg-image{background-size:cover;background-position:center;background-repeat:no-repeat}
.g-hero-dark{color:#fff}.g-hero-dark .g-lead{color:inherit;opacity:.9}.g-hero-dark .g-eyebrow{color:inherit;opacity:.85}
.g-hero-actions{display:flex;gap:.75em;flex-wrap:wrap;margin:1.6em 0 0}
.g-hero-center .g-hero-actions{justify-content:center}
@media (max-width:800px){.g-hero-with-image .g-hero-inner{grid-template-columns:1fr}}
.g-card{background:var(--color-bg,#fff);border:1px solid var(--color-border,#dde2ea);border-radius:var(--radius,10px);overflow:hidden;display:flex;flex-direction:column}
.g-card-image{width:100%;aspect-ratio:16/10;object-fit:cover}
.g-card-image-square{aspect-ratio:1;object-position:center 25%}
.g-card-image-portrait{aspect-ratio:4/5;object-position:center 20%}
.g-card-image-round{aspect-ratio:1;object-position:center 20%;border-radius:50%;width:min(62%,220px);margin:calc(var(--space,1rem)*1.5) auto 0}
.g-card-image-full{aspect-ratio:auto;height:auto;object-fit:contain}
.g-card-body{padding:calc(var(--space,1rem)*1.25)}
.g-card-body h3{margin-bottom:.35em;font-size:1.15rem}
.g-card-body p{margin-bottom:.5em;color:var(--color-muted,#5b6475)}
.g-card-body h3 a{color:inherit;text-decoration:none}.g-card-body h3 a:hover{color:var(--color-primary,#1f4fd8)}
.g-card-link{font-weight:600;text-decoration:none}
.g-label{font-size:.78em;text-transform:uppercase;letter-spacing:.06em;font-weight:600;margin-right:.4em;opacity:.8}
.g-quote{border-left:4px solid var(--color-primary,#1f4fd8);padding:.3em 0 .3em 1.2em;font-size:1.2em;margin-inline:0}
.g-quote footer{font-size:.8em;color:var(--color-muted,#5b6475)}
.g-table-wrap{overflow-x:auto;margin-bottom:1.1em}
.g-table{width:100%;border-collapse:collapse;margin:0;font-size:.95em}
.g-table th,.g-table td{text-align:left;padding:.65em .85em;border-bottom:1px solid var(--color-border,#dde2ea);vertical-align:top}
.g-table th{font-size:.8em;text-transform:uppercase;letter-spacing:.05em;color:var(--color-muted,#5b6475);border-bottom-width:2px}
.g-table img{max-height:44px;border-radius:6px}
.g-richtext img{margin:1.2em 0;border-radius:var(--radius,10px)}
.g-video{margin:0 0 1.4em}.g-video-medium{max-width:720px}.g-video-small{max-width:460px}
.g-align-center>.g-video-medium,.g-align-center>.g-video-small{margin-inline:auto}
.g-video-frame{position:relative;background:#0f1218;border-radius:var(--radius,10px);overflow:hidden}
.g-video-frame>iframe,.g-video-frame>video,.g-video-play,.g-video-play>img{position:absolute;inset:0;width:100%;height:100%;border:0;display:block}
.g-video-play>img{object-fit:cover}.g-video-frame>video{background:#000}
.g-video-play{color:#fff;text-decoration:none}
.g-video-button{position:absolute;left:50%;top:50%;width:4.4em;height:4.4em;margin:-2.2em 0 0 -2.2em;border-radius:50%;background:rgba(15,18,24,.72);border:2px solid rgba(255,255,255,.85);transition:transform .15s,background-color .15s}
.g-video-button::after{content:"";position:absolute;left:54%;top:50%;transform:translate(-50%,-50%);border-style:solid;border-width:.8em 0 .8em 1.3em;border-color:transparent transparent transparent #fff}
.g-video-play:hover .g-video-button,.g-video-play:focus-visible .g-video-button{transform:scale(1.08);background:var(--color-primary,#1f4fd8)}
.g-video-label{position:absolute;left:0;right:0;bottom:0;padding:2.2em 1.1em .9em;background:linear-gradient(transparent,rgba(0,0,0,.7));font-weight:600;line-height:1.3;text-align:left}
.g-video-label small{display:block;font-weight:400;font-size:.78em;opacity:.8}
.g-video figcaption{font-size:.88em;color:var(--color-muted,#5b6475);margin-top:.5em}
.g-accordion{margin-bottom:1.4em;text-align:left}
.g-accordion-item{border-bottom:1px solid var(--color-border,#dde2ea)}
.g-accordion-lines>.g-accordion-item:first-child{border-top:1px solid var(--color-border,#dde2ea)}
.g-accordion-boxes>.g-accordion-item{border:1px solid var(--color-border,#dde2ea);border-radius:var(--radius,10px);margin-bottom:.6em;background:var(--color-bg,#fff)}
.g-accordion-item>summary{cursor:pointer;list-style:none;display:flex;align-items:center;justify-content:space-between;gap:1em;padding:.95em .2em;font-weight:600;font-family:var(--font-heading,inherit)}
.g-accordion-boxes>.g-accordion-item>summary,.g-accordion-boxes>.g-accordion-item>.g-accordion-body{padding-inline:1.1em}
.g-accordion-item>summary::-webkit-details-marker{display:none}
.g-accordion-item>summary::after{content:"";flex:none;width:.55em;height:.55em;margin-right:.3em;border-right:2px solid currentColor;border-bottom:2px solid currentColor;transform:translateY(-25%) rotate(45deg);transition:transform .15s}
.g-accordion-item[open]>summary::after{transform:translateY(15%) rotate(-135deg)}
.g-accordion-item>summary:hover{color:var(--color-primary,#1f4fd8)}
.g-accordion-body{padding:0 .2em 1em}.g-accordion-body>:last-child{margin-bottom:0}
.g-cta{display:flex;flex-direction:column;align-items:center;text-align:center;gap:1.2em 2.5em;padding:calc(var(--space,1rem)*2.6) calc(var(--space,1rem)*2.2);border-radius:var(--radius,10px);margin-bottom:1.4em}
.g-cta-split{flex-direction:row;flex-wrap:wrap;justify-content:space-between;text-align:left}
.g-cta-split .g-cta-text{flex:1 1 340px}
.g-cta h2{margin:0 0 .35em;color:inherit}.g-cta-text p{margin:0;opacity:.92;max-width:60ch}.g-cta-center .g-cta-text p{margin-inline:auto}
.g-cta-text>:last-child{margin-bottom:0}
.g-cta-buttons{display:flex;flex-wrap:wrap;gap:.7em;margin:0;justify-content:center}
.g-cta-primary{background:var(--color-primary,#1f4fd8);color:var(--color-primary-contrast,#fff)}
.g-cta-dark{background:#151a24;color:#fff}
.g-cta-light{background:var(--color-surface,#f4f6f9);color:var(--color-text,#1c2230)}
.g-cta-outline{border:1.5px solid var(--color-border,#dde2ea);color:var(--color-text,#1c2230)}
.g-cta-primary .g-cta-main{background:var(--color-primary-contrast,#fff);color:var(--color-primary,#1f4fd8)}
.g-cta-dark .g-cta-main{background:#fff;color:#151a24}
.g-cta-light .g-cta-main,.g-cta-outline .g-cta-main{background:var(--color-primary,#1f4fd8);color:var(--color-primary-contrast,#fff)}
.g-cta-main:hover{filter:brightness(.94)}
@media (max-width:640px){.g-cta{padding:calc(var(--space,1rem)*1.8) calc(var(--space,1rem)*1.3)}.g-cta-split .g-cta-buttons{justify-content:flex-start}}
.g-social{list-style:none;margin:0 0 1.1em;padding:0;display:flex;flex-wrap:wrap;gap:.55em;align-items:center}
.g-social.g-align-center{justify-content:center}.g-social.g-align-right{justify-content:flex-end}
.g-social li{margin:0;padding:0}
.g-social-link{display:inline-flex;align-items:center;gap:.5em;min-width:2.2em;min-height:2.2em;justify-content:center;padding:.3em;border:0;border-radius:var(--radius,10px);background:none;font:inherit;font-weight:600;line-height:1.2;color:inherit;text-decoration:none;cursor:pointer;position:relative;transition:background-color .15s,color .15s,filter .15s}
.g-social-icon{width:1.25em;height:1.25em;fill:currentColor;flex:none}
.g-social-s{font-size:.85em}.g-social-l{font-size:1.3em}
.g-social-color-primary .g-social-link{color:var(--color-primary,#1f4fd8)}
.g-social-color-muted .g-social-link{color:var(--color-muted,#5b6475)}
.g-social-plain .g-social-link:hover{background:color-mix(in srgb,currentColor 10%,transparent)}
.g-social-circle .g-social-link,.g-social-square .g-social-link{background:color-mix(in srgb,currentColor 10%,transparent);padding:.5em .6em}
.g-social-circle .g-social-link{border-radius:999px}
.g-social-circle .g-social-link:hover,.g-social-square .g-social-link:hover{background:color-mix(in srgb,currentColor 20%,transparent)}
.g-social-color-primary.g-social-circle .g-social-link,.g-social-color-primary.g-social-square .g-social-link{background:var(--color-primary,#1f4fd8);color:var(--color-primary-contrast,#fff)}
.g-social-color-primary.g-social-circle .g-social-link:hover,.g-social-color-primary.g-social-square .g-social-link:hover{filter:brightness(1.12)}
.g-social-name:not(.g-social-hidden){padding-right:.25em}
.g-social-hidden{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%);white-space:nowrap}
.g-social-link.is-done::after{content:"Link copied";position:absolute;bottom:calc(100% + 6px);left:50%;transform:translateX(-50%);padding:.3em .6em;border-radius:6px;background:var(--color-text,#1c2230);color:var(--color-bg,#fff);font-size:.75rem;font-weight:500;white-space:nowrap}
.g-share{display:flex;flex-wrap:wrap;align-items:center;gap:.4em .9em;margin-bottom:1.1em}
.g-share.g-align-center{justify-content:center}.g-share.g-align-right{justify-content:flex-end}
.g-share .g-social{margin:0}
.g-share-label{font-weight:600;font-size:.9em;color:var(--color-muted,#5b6475)}
.g-slides{position:relative;display:grid;margin-bottom:1.1em;border:1px solid var(--color-border,#dde2ea);border-radius:var(--radius,10px);overflow:hidden;background:var(--color-bg,#fff)}
.g-slide{grid-area:1/1;display:grid;grid-template-columns:minmax(0,1fr);opacity:0;visibility:hidden;transition:opacity .5s,visibility .5s}
.g-slide.is-active{opacity:1;visibility:visible}
.g-slide-with-image{grid-template-columns:minmax(0,1fr) minmax(0,1.15fr)}
.g-slide-image{width:100%;height:100%;min-height:260px;max-height:440px;object-fit:cover}
.g-slide-body{align-self:center;padding:calc(var(--space,1rem)*2) calc(var(--space,1rem)*2.25) calc(var(--space,1rem)*3.4)}
.g-slide-body h3{font-size:1.55rem;margin-bottom:.45em}.g-slide-body h3 a{color:inherit;text-decoration:none}
.g-slide-text{color:var(--color-muted,#5b6475);margin-bottom:.6em}.g-slide-text>:last-child{margin-bottom:0}
.g-slides-nav{position:absolute;right:14px;bottom:12px;display:flex;align-items:center;gap:7px}
.g-slides-dot{width:10px;height:10px;padding:0;border:0;border-radius:50%;background:currentColor;opacity:.25;cursor:pointer}
.g-slides-dot.is-active{opacity:.85}
.g-slides-arrow{width:30px;height:30px;padding:0;border:1px solid var(--color-border,#dde2ea);border-radius:50%;background:var(--color-bg,#fff);color:inherit;font-size:1.25rem;line-height:1;cursor:pointer}
@media (max-width:800px){.g-slide-with-image{grid-template-columns:minmax(0,1fr)}.g-slide-image{min-height:0;max-height:240px}}
@media (prefers-reduced-motion:reduce){.g-slide{transition:none}}
.g-filter{display:flex;flex-wrap:wrap;gap:.5em;margin-bottom:calc(var(--space,1rem)*1.5)}
.g-filter-button{font:inherit;font-size:.92em;font-weight:600;padding:.4em 1.05em;border-radius:999px;border:1px solid var(--color-border,#dde2ea);background:transparent;color:inherit;cursor:pointer}
.g-filter-button:hover{border-color:currentColor}
.g-filter-button.is-active{background:var(--color-primary,#1f4fd8);border-color:var(--color-primary,#1f4fd8);color:#fff}
.g-filterable [data-g-value][hidden]{display:none!important}
.g-gallery{display:grid;grid-template-columns:repeat(3,1fr);gap:calc(var(--space,1rem)*.75);margin-bottom:1.1em}
.g-gallery-2{grid-template-columns:repeat(2,1fr)}.g-gallery-4{grid-template-columns:repeat(4,1fr)}
.g-gallery-item{display:block;overflow:hidden;border-radius:var(--radius,10px)}
.g-gallery-item img{display:block;width:100%;aspect-ratio:4/3;object-fit:cover;transition:transform .2s}
.g-gallery-square .g-gallery-item img{aspect-ratio:1}
.g-gallery-full .g-gallery-item img{aspect-ratio:auto;object-fit:contain}
.g-gallery[data-g-lightbox] .g-gallery-item{cursor:zoom-in}.g-gallery-item:hover img{transform:scale(1.03)}
@media (max-width:800px){.g-gallery,.g-gallery-4{grid-template-columns:repeat(2,1fr)}}
.g-lightbox{border:0;padding:0;background:transparent;max-width:100vw;max-height:100vh;overflow:visible}
.g-lightbox::backdrop{background:rgba(0,0,0,.88)}
.g-lightbox img{display:block;max-width:92vw;max-height:88vh;border-radius:6px}
.g-lightbox button{position:fixed;border:0;background:rgba(0,0,0,.45);color:#fff;font-size:2rem;line-height:1;width:1.6em;height:1.6em;border-radius:50%;cursor:pointer}
.g-lightbox-close{top:16px;right:16px}.g-lightbox-prev{left:16px;top:50%;transform:translateY(-50%)}.g-lightbox-next{right:16px;top:50%;transform:translateY(-50%)}
.g-lightbox-single .g-lightbox-prev,.g-lightbox-single .g-lightbox-next{display:none}
.g-list{padding-left:1.2em}.g-list li{margin-bottom:.4em}
.g-list-meta{color:var(--color-muted,#5b6475)}.g-list-meta::before{content:"· "}
.g-nav ul{list-style:none;margin:0;padding:0;display:flex;gap:.25em 1.5em;flex-wrap:wrap}
.g-nav-vertical ul{flex-direction:column}
.g-nav ul ul{padding-left:1em;font-size:.95em}
.g-nav a{text-decoration:none;color:inherit;font-weight:500}
.g-nav a:hover,.g-nav .is-active>a{color:var(--color-primary,#1f4fd8)}
.g-placeholder{border:2px dashed var(--color-border,#dde2ea);border-radius:var(--radius,10px);padding:2em;text-align:center;color:var(--color-muted,#5b6475);font-size:.9em}
.g-render-error{border:1px solid #d92d20;background:#fef3f2;color:#912018;border-radius:8px;padding:.8em 1em;font:13px/1.5 ui-monospace,Menlo,monospace;margin:.5em 0;white-space:pre-wrap}
.site-brand{display:inline-flex;align-items:center;gap:.6em}
.site-logo{display:block;height:var(--header-logo-height,36px);width:auto;max-width:100%}
.footer-logos{display:flex;flex-wrap:wrap;align-items:center;justify-content:var(--footer-logo-align,flex-start);gap:1rem var(--footer-logo-gap,2rem);margin-bottom:1.25rem}
.footer-logos a{display:block;line-height:0}
.footer-logos img{display:block;height:var(--footer-logo-height,48px);width:auto;max-width:100%}
.site-header-inner>.site-social{margin:0;flex-wrap:nowrap}
.site-header-inner:has(>.site-social)>.g-nav{margin-left:auto}
@media (max-width:640px){.site-header-inner:has(>.site-social){flex-wrap:wrap;gap:.2rem 1.25rem;padding-block:.5rem}.site-header-inner>.site-social{margin-left:auto}}
.site-footer .site-social{margin-bottom:1rem}
.site-footer .g-social-plain.g-align-left{margin-left:-.3em}
.footer-links{list-style:none;margin:0 0 1rem;padding:0;display:flex;flex-wrap:wrap;gap:.25em 1.5em}
"""

# Site-wide footer placement (Settings → Footer). Appended after the theme's stylesheets so the
# choice applies whatever the theme does. Works for a footer that is a direct child of <body>,
# as in the default layout.
_FOOTER_BOTTOM = """body { min-height: 100vh; min-height: 100dvh; display: flex; flex-direction: column; }
body > main { flex: 1 0 auto; }
body:not(:has(> main)) > footer, body:not(:has(> main)) > .site-footer { margin-top: auto; }
"""
# Footer screen → Logo alignment: label and the justify-content value it stands for.
FOOTER_LOGO_ALIGN = {
    "left": ("Left", "flex-start"),
    "center": ("Centre", "center"),
    "right": ("Right", "flex-end"),
    "spread": ("Spread across the full width", "space-between"),
}

FOOTER_MODES = {
    "normal": ("After the content", ""),
    "bottom": ("At the bottom of the window when the page is short", _FOOTER_BOTTOM),
    "sticky": ("Always visible at the bottom of the window",
               _FOOTER_BOTTOM + "body > footer, body > .site-footer { position: sticky; bottom: 0; z-index: 50; }\n"),
}

DEFAULT_LAYOUT = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{{ page.seo_title }}{% if not page.is_home %} · {{ site.name }}{% endif %}</title>
  {{ head_tags }}
</head>
<body>
  {% include "header" %}
  <main>
    {{ content }}
  </main>
  {% include "footer" %}
</body>
</html>
"""

BLANK_LAYOUT = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{{ page.seo_title }}</title>
  {{ head_tags }}
</head>
<body>
  {{ content }}
</body>
</html>
"""

# The header partial before the Header screen existed; one still equal to this has not been customised.
LEGACY_HEADER = """<header class="site-header">
  <div class="g-container site-header-inner">
    <a class="site-brand" href="/">{{ site.name }}</a>
    <nav class="g-nav g-nav-horizontal" aria-label="Main">
      <ul>
        {% for item in nav %}
        <li{% if item.active %} class="is-active"{% endif %}><a href="{{ item.url }}">{{ item.title }}</a></li>
        {% endfor %}
      </ul>
    </nav>
  </div>
</header>
"""

# The standard header before it could show social icons.
HEADER_BEFORE_SOCIAL = """<header class="site-header">
  <div class="g-container site-header-inner">
    <a class="site-brand" href="/">
      {%- if site.header.logo %}<img class="site-logo" src="{{ media_url(site.header.logo) }}" alt="{{ '' if site.header.show_title else site.name }}">{% endif %}
      {%- if site.header.show_title or not site.header.logo %}<span>{{ site.name }}</span>{% endif -%}
    </a>
    <nav class="g-nav g-nav-horizontal" aria-label="Main">
      <ul>
        {% for item in nav %}
        <li{% if item.active %} class="is-active"{% endif %}><a href="{{ item.url }}">{{ item.title }}</a></li>
        {% endfor %}
      </ul>
    </nav>
  </div>
</header>
"""


# site.header is filled in from the Header screen: an optional logo beside (or instead of) the site name,
# and the social icons when they are switched on there.
DEFAULT_HEADER = """<header class="site-header">
  <div class="g-container site-header-inner">
    <a class="site-brand" href="/">
      {%- if site.header.logo %}<img class="site-logo" src="{{ media_url(site.header.logo) }}" alt="{{ '' if site.header.show_title else site.name }}">{% endif %}
      {%- if site.header.show_title or not site.header.logo %}<span>{{ site.name }}</span>{% endif -%}
    </a>
    <nav class="g-nav g-nav-horizontal" aria-label="Main">
      <ul>
        {% for item in nav %}
        <li{% if item.active %} class="is-active"{% endif %}><a href="{{ item.url }}">{{ item.title }}</a></li>
        {% endfor %}
      </ul>
    </nav>
    {{ site.header.social }}
  </div>
</header>
"""

# Header partials that nobody has customised: safe to swap for DEFAULT_HEADER.
UNTOUCHED_HEADERS = (LEGACY_HEADER, HEADER_BEFORE_SOCIAL)

# The footer partial before the Footer screen existed. A footer still equal to this has not been
# customised, so it is safe to swap for DEFAULT_FOOTER.
LEGACY_FOOTER = """<footer class="site-footer">
  <div class="g-container">
    <p>© {{ now.year }} {{ site.name }}{% if site.tagline %} — {{ site.tagline }}{% endif %}</p>
  </div>
</footer>
"""

# The standard footer before it could show social icons.
FOOTER_BEFORE_SOCIAL = """<footer class="site-footer">
  <div class="g-container">
    {% if site.footer.logos %}
    <div class="footer-logos">
      {% for logo in site.footer.logos %}
      {% if logo.url %}<a href="{{ logo.url }}"><img src="{{ media_url(logo.image) }}" alt="{{ logo.alt }}"></a>
      {% else %}<img src="{{ media_url(logo.image) }}" alt="{{ logo.alt }}">{% endif %}
      {% endfor %}
    </div>
    {% endif %}
    {% if site.footer.links %}
    <ul class="footer-links">
      {% for link in site.footer.links %}<li><a href="{{ link.url }}">{{ link.label }}</a></li>
      {% endfor %}
    </ul>
    {% endif %}
    {% if site.footer.text %}
    {% for line in site.footer.text %}<p>{{ line }}</p>
    {% endfor %}
    {% else %}
    <p>© {{ now.year }} {{ site.name }}{% if site.tagline %} — {{ site.tagline }}{% endif %}</p>
    {% endif %}
  </div>
</footer>
"""


# site.footer is filled in from the Footer screen: logos, links, social icons and text lines.
DEFAULT_FOOTER = """<footer class="site-footer">
  <div class="g-container">
    {% if site.footer.logos %}
    <div class="footer-logos">
      {% for logo in site.footer.logos %}
      {% if logo.url %}<a href="{{ logo.url }}"><img src="{{ media_url(logo.image) }}" alt="{{ logo.alt }}"></a>
      {% else %}<img src="{{ media_url(logo.image) }}" alt="{{ logo.alt }}">{% endif %}
      {% endfor %}
    </div>
    {% endif %}
    {% if site.footer.links %}
    <ul class="footer-links">
      {% for link in site.footer.links %}<li><a href="{{ link.url }}">{{ link.label }}</a></li>
      {% endfor %}
    </ul>
    {% endif %}
    {{ site.footer.social }}
    {% if site.footer.text %}
    {% for line in site.footer.text %}<p>{{ line }}</p>
    {% endfor %}
    {% else %}
    <p>© {{ now.year }} {{ site.name }}{% if site.tagline %} — {{ site.tagline }}{% endif %}</p>
    {% endif %}
  </div>
</footer>
"""

UNTOUCHED_FOOTERS = (LEGACY_FOOTER, FOOTER_BEFORE_SOCIAL)

DEFAULT_STYLESHEET = """/* Theme styles. Core block styles are loaded before this file. */
.site-header {
  border-bottom: 1px solid var(--color-border);
  background: var(--color-bg);
  position: sticky;
  top: 0;
  z-index: 10;
}
.site-header-inner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 2rem;
  min-height: 68px;
}
.site-brand {
  font-family: var(--font-heading);
  font-weight: 800;
  font-size: 1.2rem;
  letter-spacing: -0.01em;
  color: var(--color-text);
  text-decoration: none;
}
.site-footer {
  border-top: 1px solid var(--color-border);
  padding-block: 2.5rem;
  margin-top: 4rem;
  color: var(--color-muted);
  font-size: 0.9rem;
}
.site-footer p { margin: 0; }
"""
