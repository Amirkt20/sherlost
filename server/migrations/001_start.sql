-- Organisations live on the first shard only. Everything else lives on the shard of its organisation.
CREATE TABLE orgs (
  id           text PRIMARY KEY CHECK (id ~ '^[a-z0-9-]{2,40}$'),
  name         text NOT NULL,
  shard        int  NOT NULL DEFAULT 0,
  tell_from    real NOT NULL DEFAULT 0.80,
  show_from    real NOT NULL DEFAULT 0.12,
  self_service boolean NOT NULL DEFAULT true,
  keep_days    int  NOT NULL DEFAULT 90 CHECK (keep_days BETWEEN 1 AND 730),
  places       jsonb NOT NULL DEFAULT '[]',
  made_at      timestamptz NOT NULL DEFAULT now()
);

-- Ids are UUIDv7: they start with the time. Cutting the tables at the first id of each month gives
-- monthly partitions, and a lookup by id alone still goes straight to the right one.
CREATE TABLE items (
  id          uuid PRIMARY KEY,
  org         text NOT NULL,
  status      text NOT NULL CHECK (status IN ('looking','on_shelf','reserved','returned','expired','unreadable')),
  place       text NOT NULL,
  found_at    timestamptz NOT NULL,
  finder      text NOT NULL,
  finder_name text NOT NULL,
  photo       text NOT NULL,
  note        text NOT NULL DEFAULT '',
  kind        text,
  colours     text[] NOT NULL DEFAULT '{}',
  words       text[] NOT NULL DEFAULT '{}',
  size        int[]  NOT NULL DEFAULT '{}',
  private     boolean NOT NULL DEFAULT true,  -- keys, cards and medicine: others see a drawing, not the photo
  changed_at  timestamptz NOT NULL DEFAULT now()
) PARTITION BY RANGE (id);
CREATE INDEX items_shelf  ON items (org, status, id DESC);
CREATE INDEX items_finder ON items (finder, id DESC);
CREATE INDEX items_photos ON items (org, id) WHERE photo <> '';  -- finds old photos to delete, however long the history gets

CREATE TABLE reports (
  id          uuid PRIMARY KEY,
  org         text NOT NULL,
  status      text NOT NULL CHECK (status IN ('open','closed')),
  place       text,
  lost_at     timestamptz NOT NULL,
  owner       text NOT NULL,
  owner_name  text NOT NULL,
  describe    text NOT NULL DEFAULT '',
  kind        text,
  colours     text[] NOT NULL DEFAULT '{}',
  words       text[] NOT NULL DEFAULT '{}',
  photos      jsonb  NOT NULL DEFAULT '[]',
  seen        boolean NOT NULL DEFAULT false,
  changed_at  timestamptz NOT NULL DEFAULT now()
) PARTITION BY RANGE (id);
CREATE INDEX reports_owner ON reports (owner, id DESC);
CREATE INDEX reports_open  ON reports (org, status, id DESC);

CREATE TABLE matches (
  item     uuid NOT NULL REFERENCES items(id) ON DELETE CASCADE,
  report   uuid NOT NULL REFERENCES reports(id) ON DELETE CASCADE,
  org      text NOT NULL,
  sure     real NOT NULL,
  verdict  text NOT NULL CHECK (verdict IN ('tell','ask','drop')),
  look     real NOT NULL,
  details  int,
  lines    jsonb NOT NULL DEFAULT '[]',
  photo    int   NOT NULL DEFAULT 0,
  reasons  jsonb NOT NULL DEFAULT '{}',
  refused  boolean NOT NULL DEFAULT false,
  made_at  timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (item, report)
);
CREATE INDEX matches_report ON matches (report, sure DESC);

CREATE TABLE claims (
  id         uuid PRIMARY KEY,
  org        text NOT NULL,
  item       uuid NOT NULL REFERENCES items(id) ON DELETE CASCADE,
  report     uuid REFERENCES reports(id) ON DELETE SET NULL,
  owner      text NOT NULL,
  owner_name text NOT NULL,
  answer     text NOT NULL,
  fits       boolean,
  sure       real,
  status     text NOT NULL CHECK (status IN ('waiting','approved','declined','returned')),
  by_desk    boolean NOT NULL DEFAULT false,
  decided_by text,
  decided_at timestamptz,
  code       text,
  made_at    timestamptz NOT NULL DEFAULT now(),
  done_at    timestamptz
);
-- The rule that matters most is kept by the database, so it holds whatever number of copies is running:
-- one item can be promised to one person only, and one person claims an item once.
CREATE UNIQUE INDEX one_owner_per_item   ON claims (item) WHERE status IN ('approved','returned');
CREATE UNIQUE INDEX one_claim_per_person ON claims (item, owner) WHERE status <> 'declined';
CREATE INDEX claims_desk ON claims (org, status, made_at);
CREATE UNIQUE INDEX claims_code ON claims (org, code) WHERE status = 'approved';

-- Work for the queue is written in the same transaction as the thing it belongs to.
-- If the queue is down at that moment, the work waits here instead of getting lost.
CREATE TABLE outbox (
  id      bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  topic   text NOT NULL,
  body    jsonb NOT NULL,
  made_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE history (
  id   bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  org  text NOT NULL,
  item uuid NOT NULL,
  who  text NOT NULL,
  what text NOT NULL,
  at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX history_item ON history (item, id);

CREATE FUNCTION first_id(at timestamptz) RETURNS uuid LANGUAGE sql IMMUTABLE AS $$
  SELECT (lpad(to_hex((extract(epoch FROM at) * 1000)::bigint), 12, '0') || repeat('0', 20))::uuid
$$;

-- Creates the partition of one month, for both big tables.
CREATE FUNCTION add_month(day date) RETURNS void LANGUAGE plpgsql AS $$
DECLARE
  first timestamptz := date_trunc('month', day::timestamp) AT TIME ZONE 'UTC';
  after timestamptz := (date_trunc('month', day::timestamp) + interval '1 month') AT TIME ZONE 'UTC';
  parent text; part text;
BEGIN
  FOREACH parent IN ARRAY ARRAY['items','reports'] LOOP
    part := parent || to_char(day, '_YYYY_MM');
    IF to_regclass(part) IS NULL THEN
      EXECUTE format('CREATE TABLE %I PARTITION OF %I FOR VALUES FROM (%L) TO (%L)', part, parent, first_id(first), first_id(after));
    END IF;
  END LOOP;
END $$;
