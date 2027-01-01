import { useEffect, useState } from 'react';
import { request } from './api';
import { DraftToolbar, type Draft } from './draft';
import { Field, FieldErrors, matchIssues, type Source } from './editor-fields';
import { MarginFields, PageOutline, PrintPicker } from './print-picker';
import { offeredFor } from './print-profiles';
import type { ProjectTypes } from './types';

// Book settings: what the book is (project details), how the author files it
// (catalog) and how it prints (page size, paper, margins). Content lives in Pages or Puzzles and
// KDP metadata in Publishing; this page links there instead of repeating them. Python
// validates every value when the draft is checked or saved.

type Book = Source['book'];

export function Settings({ d }: { d: Draft }) {
  const source = d.draft;
  const issues = d.issues;
  const coloring = Boolean(source.coloring);
  const base = `/books/${encodeURIComponent(d.key)}`;
  const [profiles, setProfiles] = useState<ProjectTypes['profiles']>();
  useEffect(() => {
    const controller = new AbortController();
    request<ProjectTypes>('/api/project-types', controller.signal)
      .then((data) => setProfiles(data.profiles))
      .catch(() => !controller.signal.aborted && setProfiles([]));
    return () => controller.abort();
  }, []);

  const book = (patch: Partial<Book>) =>
    d.change({ ...source, book: { ...source.book, ...patch } });
  const optional = (key: 'subtitle' | 'author' | 'imprint' | 'description') => (value: string) =>
    book({ [key]: value.trim() === '' ? null : value });
  const catalog = (key: 'subject' | 'collection', value: string) => {
    const next = { ...(source.catalog ?? {}) };
    if (value.trim()) next[key] = value;
    else delete next[key];
    const rest = { ...source };
    delete rest.catalog;
    d.change(Object.keys(next).length ? { ...rest, catalog: next } : rest);
  };
  const print = (next: Source['print']) => {
    const rest = { ...source };
    delete rest.print;
    d.change(next ? { ...rest, print: next } : rest);
  };
  const margins = source.print?.margins;
  const offered = (profiles ?? []).filter((p) => offeredFor(p, coloring));
  const choice = offered.find((p) => p.id === source.print?.profile);
  const unsaved = JSON.stringify(source.print) !== JSON.stringify(d.saved.source?.print);

  return (
    <div className="editor settings">
      <DraftToolbar d={d} title="Settings" jump={{ href: `${base}/print`, label: 'Print proof' }} />
      <div className="settings-grid">
        <section aria-labelledby="settings-project">
          <h3 id="settings-project">Project details</h3>
          <p className="small muted">
            The book itself: printed on the title page and cover and sent to KDP from Publishing.
            Changing them makes the built interior and cover out of date.
          </p>
          <div className="field-pair">
            <Field
              label="Book title"
              path="book.title"
              value={source.book.title}
              issues={issues}
              onChange={(title) => book({ title })}
            />
            <Field
              label="Subtitle (optional)"
              path="book.subtitle"
              value={source.book.subtitle ?? ''}
              issues={issues}
              onChange={optional('subtitle')}
            />
          </div>
          <div className="field-pair">
            <Field
              label="Author or pen name (optional)"
              path="book.author"
              value={source.book.author ?? ''}
              issues={issues}
              onChange={optional('author')}
            />
            <Field
              label="Imprint or publisher (optional)"
              path="book.imprint"
              value={source.book.imprint ?? ''}
              issues={issues}
              onChange={optional('imprint')}
            />
          </div>
          <Field
            label="Language"
            path="book.language"
            value={source.book.language}
            issues={issues}
            hint="A language tag such as en or fr-CA. Publishing checks it against KDP's paperback languages."
            onChange={(language) => book({ language })}
          />
          <Field
            label="Book description (optional)"
            path="book.description"
            value={source.book.description ?? ''}
            issues={issues}
            multiline
            hint="Your own note about the book, shown in Studio. The KDP description is separate, in Publishing."
            onChange={optional('description')}
          />
          <p className="small muted">
            Folder <code>{d.key}</code> · book ID <code>{source.book.id}</code> (fixed once created)
          </p>
        </section>

        <section aria-labelledby="settings-catalog">
          <h3 id="settings-catalog">Catalog</h3>
          <p className="small muted">
            How you file this book in your library. Nothing is printed or sent to KDP; a collection
            is not a KDP series (that is in Publishing).
          </p>
          <FieldErrors id="catalog" issues={matchIssues(issues, 'catalog')} />
          <div className="field-pair">
            <Field
              label="Subject (optional)"
              path="catalog.subject"
              value={source.catalog?.subject ?? ''}
              issues={issues}
              onChange={(value) => catalog('subject', value)}
            />
            <Field
              label="Collection (optional)"
              path="catalog.collection"
              value={source.catalog?.collection ?? ''}
              issues={issues}
              onChange={(value) => catalog('collection', value)}
            />
          </div>
        </section>

        <section aria-labelledby="settings-print">
          <h3 id="settings-print">Print settings</h3>
          {profiles === undefined ? (
            <p className="small muted">Reading page sizes…</p>
          ) : (
            <PrintPicker
              path="print.profile"
              profiles={offered}
              value={source.print?.profile ?? ''}
              none="Not chosen: Print proof decides"
              coloring={coloring}
              notes={{ issues, findings: [] }}
              hint="KDP calls this the trim size. The paper sets how thick the spine is. Every page prints in black ink."
              onChange={(profile) =>
                print(profile ? { profile, ...(margins && { margins }) } : undefined)
              }
            />
          )}
          {choice && (
            <div className="print-margins">
              <MarginFields
                choice={choice}
                value={margins}
                issues={issues}
                onChange={(next) => print({ profile: choice.id, ...(next && { margins: next }) })}
              />
              <PageOutline choice={choice} margins={margins} />
            </div>
          )}
          <p className="small muted">
            {coloring &&
              'Full bleed makes every page of the file 0.125 in wider and 0.25 in taller, and KDP trims it; drawings may then fill the page in Pages. '}
            Saving a change here makes the built interior and the cover out of date; Print proof and
            Cover then rebuild with it. A smaller page can make a word-search grid too small to
            print; the build then says so.
          </p>
          {unsaved && <p className="small">This change is not saved yet.</p>}
        </section>

        <section aria-labelledby="settings-elsewhere">
          <h3 id="settings-elsewhere">Content and publishing</h3>
          <ul className="link-list">
            {coloring ? (
              <>
                <li>
                  <a href={`${base}/artwork`}>Artwork</a>: import drawings and prepare line art.
                </li>
                <li>
                  <a href={`${base}/pages`}>Pages</a>: page order, dividers, front and back matter,
                  borders, placement and page numbers.
                </li>
              </>
            ) : (
              <>
                <li>
                  <a href={`${base}/edit`}>Puzzles</a>: word banks, grids and puzzle definitions.
                </li>
                <li>
                  <a href={`${base}/book`}>Book</a>: matter, order and page numbers.
                </li>
              </>
            )}
            <li>
              <a href={`${base}/publishing`}>Publishing</a>: KDP description, keywords, categories
              and declarations.
            </li>
          </ul>
        </section>
      </div>
    </div>
  );
}
