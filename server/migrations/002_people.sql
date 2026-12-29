-- People sign in with their own account and can use every place. People, places and who works where live on
-- the first shard, because they belong together. Everything that is found or lost stays on the shard of its place.
ALTER TABLE orgs
  ADD COLUMN desk    text   NOT NULL DEFAULT '',  -- where to bring and collect things
  ADD COLUMN hours   text   NOT NULL DEFAULT '',
  ADD COLUMN domains text[] NOT NULL DEFAULT '{}';  -- when filled, only these e-mail domains can report and claim

CREATE TABLE people (
  id        uuid PRIMARY KEY,
  email     text NOT NULL,
  name      text NOT NULL,
  password  text,                               -- Argon2id. Empty for somebody who only signs in with Google
  confirmed boolean NOT NULL DEFAULT false,     -- the address is really theirs
  mails     boolean NOT NULL DEFAULT true,      -- wants to hear about matches and claims
  era       int  NOT NULL DEFAULT 1,            -- one higher, and every device has to sign in again
  made_at   timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX people_email ON people (lower(email));

-- The same person can come in through Google, or through the account of a university.
CREATE TABLE logins (
  issuer  text NOT NULL,
  subject text NOT NULL,
  person  uuid NOT NULL REFERENCES people(id) ON DELETE CASCADE,
  PRIMARY KEY (issuer, subject)
);
CREATE INDEX logins_person ON logins (person);

CREATE TABLE staff (
  org    text NOT NULL REFERENCES orgs(id) ON DELETE CASCADE,
  person uuid NOT NULL REFERENCES people(id) ON DELETE CASCADE,
  role   text NOT NULL CHECK (role IN ('desk','manager')),
  since  timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (org, person)
);
CREATE INDEX staff_person ON staff (person);

CREATE TABLE invites (
  secret  text PRIMARY KEY,                     -- the SHA-256 of what is in the link, so this table opens nothing
  org     text NOT NULL REFERENCES orgs(id) ON DELETE CASCADE,
  role    text NOT NULL CHECK (role IN ('desk','manager')),
  made_by text NOT NULL,
  until   timestamptz NOT NULL,
  used_by uuid REFERENCES people(id) ON DELETE SET NULL,
  used_at timestamptz
);

-- The first version had demo people without an account. Their things can never belong to anyone, so they go,
-- together with the photos and the vectors.
INSERT INTO outbox (topic, body)
SELECT 'look:erase', jsonb_build_object('ids', jsonb_agg(DISTINCT id), 'keys', coalesce(jsonb_agg(key) FILTER (WHERE key IS NOT NULL), '[]')) FROM (
  SELECT id, org || '/items/' || id || '/' || file AS key FROM items, unnest(ARRAY['upload','photo.jpg','cut.webp','full.webp']) AS file WHERE finder LIKE 'demo#%'
  UNION ALL SELECT id, NULL FROM reports WHERE owner LIKE 'demo#%'
  UNION ALL SELECT id, p->>'key' FROM reports, jsonb_array_elements(photos) p WHERE owner LIKE 'demo#%'
  UNION ALL SELECT id, p->>'cut' FROM reports, jsonb_array_elements(photos) p WHERE owner LIKE 'demo#%'
) AS old HAVING count(*) > 0;
DELETE FROM items WHERE finder LIKE 'demo#%';
DELETE FROM reports WHERE owner LIKE 'demo#%';
DELETE FROM orgs WHERE id IN ('riverside', 'station');
