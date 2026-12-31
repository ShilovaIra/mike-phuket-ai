CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE IF NOT EXISTS users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    first_source TEXT NOT NULL DEFAULT 'unknown',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS identities (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    channel TEXT NOT NULL,
    external_id TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (channel, external_id)
);

CREATE TABLE IF NOT EXISTS conversations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    source TEXT NOT NULL DEFAULT 'unknown',
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'closed')),
    started_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    ended_at TIMESTAMPTZ
);

CREATE UNIQUE INDEX IF NOT EXISTS one_active_conversation_per_user
    ON conversations (user_id)
    WHERE status = 'active';

CREATE TABLE IF NOT EXISTS messages (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id UUID NOT NULL REFERENCES conversations (id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant', 'system')),
    content TEXT NOT NULL,
    metadata JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS messages_conversation_created
    ON messages (conversation_id, created_at DESC, id DESC);

CREATE TABLE IF NOT EXISTS topic_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    topic TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS topic_events_topic_created
    ON topic_events (topic, created_at DESC);

CREATE INDEX IF NOT EXISTS topic_events_user_topic
    ON topic_events (user_id, topic, created_at DESC);

CREATE TABLE IF NOT EXISTS leads (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id UUID NOT NULL REFERENCES conversations (id) ON DELETE CASCADE,
    source TEXT NOT NULL,
    snapshot JSONB NOT NULL DEFAULT '{}',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (conversation_id)
);

CREATE TABLE IF NOT EXISTS webhook_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    event_type TEXT NOT NULL,
    payload_ref TEXT NOT NULL,
    payload JSONB NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'sent', 'failed')),
    attempts INT NOT NULL DEFAULT 0,
    next_retry_at TIMESTAMPTZ,
    last_error TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS webhook_events_pending
    ON webhook_events (status, next_retry_at)
    WHERE status = 'pending';

CREATE TABLE IF NOT EXISTS partner_types (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    slug TEXT NOT NULL UNIQUE,
    is_menu_visible BOOLEAN NOT NULL DEFAULT true,
    sort_order INT NOT NULL DEFAULT 0,
    button_label TEXT NOT NULL,
    topic_label TEXT NOT NULL,
    intro TEXT NOT NULL,
    fallback TEXT NOT NULL,
    caption_emoji TEXT NOT NULL,
    caption_cta TEXT NOT NULL,
    button_template TEXT NOT NULL,
    follow_up_text TEXT NOT NULL DEFAULT '',
    choice_phrase TEXT NOT NULL DEFAULT ''
);

-- Existing databases used slug as the primary key. Give each row its own id
-- before partners stop storing the slug.
DO $$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM information_schema.columns
        WHERE table_schema = 'public'
          AND table_name = 'partner_types'
          AND column_name = 'id'
    ) THEN
        RETURN;
    END IF;

    ALTER TABLE partners DROP CONSTRAINT IF EXISTS partners_type_fkey;

    ALTER TABLE partner_types ADD COLUMN id UUID;
    UPDATE partner_types SET id = gen_random_uuid() WHERE id IS NULL;
    ALTER TABLE partner_types ALTER COLUMN id SET DEFAULT gen_random_uuid();
    ALTER TABLE partner_types ALTER COLUMN id SET NOT NULL;
    ALTER TABLE partner_types DROP CONSTRAINT partner_types_pkey;
    ALTER TABLE partner_types ADD PRIMARY KEY (id);
    ALTER TABLE partner_types ADD CONSTRAINT partner_types_slug_key UNIQUE (slug);
END $$;

ALTER TABLE partner_types
    ADD COLUMN IF NOT EXISTS follow_up_text TEXT NOT NULL DEFAULT '';

ALTER TABLE partner_types
    ADD COLUMN IF NOT EXISTS choice_phrase TEXT NOT NULL DEFAULT '';

INSERT INTO partner_types (
    slug,
    is_menu_visible,
    sort_order,
    button_label,
    topic_label,
    intro,
    fallback,
    caption_emoji,
    caption_cta,
    button_template,
    follow_up_text,
    choice_phrase
)
VALUES
(
    'money_exchange',
    true,
    10,
    E'💰 \nОбмен Рублей',
    '💰 Обмен',
    'Вот партнёры для обмена рублей:',
    'Пока нет доступных партнёров по обмену. Напишите Майку — подскажу, что можно сделать.',
    '💰',
    '⬇️ Обменять сейчас ⬇️',
    'Обменять с {name}',
    'Как прошел обмен? Нужна ли ещё помощь? 😊',
    'обмен рублей'
),
(
    'vehicle_rental',
    true,
    20,
    E'🛵 \nАренда транспорта',
    '🛵 Аренда транспорта',
    'Вот партнёры по аренде транспорта:',
    'Пока нет доступных партнёров по аренде транспорта. Напишите Майку — подскажу, что можно сделать.',
    '🛵',
    '⬇️ Арендовать сейчас ⬇️',
    'Арендовать у {name}',
    '',
    'аренду транспорта'
),
(
    'excursions',
    true,
    30,
    E'🇹🇭 \nЭкскурсии',
    '🇹🇭 Экскурсии',
    'Вот партнёры по экскурсиям:',
    'Пока нет доступных партнёров по экскурсиям. Напишите Майку — подскажу, что можно сделать.',
    '🇹🇭',
    '⬇️ Забронировать сейчас ⬇️',
    'Забронировать с {name}',
    'Как все прошло? Получилось ли воспользоваться рекомендацией? 😊',
    'экскурсии'
),
(
    'esim',
    true,
    40,
    E'📱 \neSIM',
    '📱 eSIM',
    'Чтобы в любой стране оставаться на связи, можно приобрести eSIM в этом боте:',
    'Пока нет доступного бота для покупки eSIM. Напишите Майку — подскажу, что можно сделать.',
    '📱',
    '⬇️ Купить eSIM ⬇️',
    'Купить eSIM',
    '',
    'eSIM'
)
ON CONFLICT (slug) DO UPDATE SET
    is_menu_visible = EXCLUDED.is_menu_visible,
    sort_order = EXCLUDED.sort_order,
    button_label = EXCLUDED.button_label,
    topic_label = EXCLUDED.topic_label,
    intro = EXCLUDED.intro,
    fallback = EXCLUDED.fallback,
    caption_emoji = EXCLUDED.caption_emoji,
    caption_cta = EXCLUDED.caption_cta,
    button_template = EXCLUDED.button_template,
    follow_up_text = EXCLUDED.follow_up_text,
    choice_phrase = CASE
        WHEN partner_types.choice_phrase = '' THEN EXCLUDED.choice_phrase
        ELSE partner_types.choice_phrase
    END;

CREATE TABLE IF NOT EXISTS partners (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name TEXT NOT NULL,
    partner_type_id UUID NOT NULL REFERENCES partner_types (id) ON DELETE RESTRICT,
    referral_url TEXT NOT NULL,
    blurb TEXT,
    logo_path TEXT,
    is_active BOOLEAN NOT NULL DEFAULT true,
    sort_order INT NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

ALTER TABLE partners ADD COLUMN IF NOT EXISTS logo_path TEXT;

CREATE TABLE IF NOT EXISTS advertisers (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name TEXT NOT NULL,
    blurb TEXT,
    logo_path TEXT,
    is_active BOOLEAN NOT NULL DEFAULT true,
    sort_order INT NOT NULL DEFAULT 0,
    whatsapp TEXT,
    telegram TEXT,
    site TEXT,
    phone TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

ALTER TABLE advertisers ADD COLUMN IF NOT EXISTS whatsapp TEXT;
ALTER TABLE advertisers ADD COLUMN IF NOT EXISTS telegram TEXT;
ALTER TABLE advertisers ADD COLUMN IF NOT EXISTS site TEXT;
ALTER TABLE advertisers ADD COLUMN IF NOT EXISTS phone TEXT;

-- Replace the slug column with a foreign key to partner_types.id.
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM information_schema.columns
        WHERE table_schema = 'public'
          AND table_name = 'partners'
          AND column_name = 'type'
    ) THEN
        RETURN;
    END IF;

    ALTER TABLE partners ADD COLUMN IF NOT EXISTS partner_type_id UUID;
    UPDATE partners AS partner
    SET partner_type_id = partner_type.id
    FROM partner_types AS partner_type
    WHERE partner.partner_type_id IS NULL
      AND partner.type = partner_type.slug;

    ALTER TABLE partners DROP CONSTRAINT IF EXISTS partners_type_fkey;
    DROP INDEX IF EXISTS partners_type_active_sort;
    ALTER TABLE partners DROP COLUMN type;
END $$;

DO $$
BEGIN
    ALTER TABLE partners
        ADD CONSTRAINT partners_partner_type_id_fkey
        FOREIGN KEY (partner_type_id) REFERENCES partner_types (id) ON DELETE RESTRICT;
EXCEPTION
    WHEN duplicate_object THEN NULL;
END $$;

ALTER TABLE partners ALTER COLUMN partner_type_id SET NOT NULL;

CREATE INDEX IF NOT EXISTS partners_type_active_sort
    ON partners (partner_type_id, sort_order)
    WHERE is_active;

INSERT INTO partners (id, name, partner_type_id, referral_url, blurb, logo_path, is_active, sort_order)
SELECT
    seed.id,
    seed.name,
    partner_type.id,
    seed.referral_url,
    seed.blurb,
    seed.logo_path,
    seed.is_active,
    seed.sort_order
FROM (
    VALUES
    (
        '00000000-0000-4000-8000-000000000001'::uuid,
        'Money Shop',
        'money_exchange',
        'https://moneyshopphuket.online/links/pp413',
        'Money Shop - Сеть обменных офисов на Пхукете!',
        'media/partners/moneyshop.jpeg',
        true,
        1
    ),
    (
        '00000000-0000-4000-8000-000000000002'::uuid,
        'Ex24.pro',
        'money_exchange',
        'https://ex24qr.com/epihelgnld',
        'Лицензированный обмен валюты. Таиланд, Вьетнам, ОАЭ, Китай, Бали. Переводы по всему миру.',
        'media/partners/ex24pro.png',
        true,
        2
    ),
    (
        '00000000-0000-4000-8000-000000000003'::uuid,
        'Остров Сокровищ',
        'excursions',
        'https://tisland.link/excurs?ref=72s5z3yp3jb79r7',
        'С 2003 года в туризме. Авторские групповые и индивидуальные экскурсии.',
        'media/partners/excursions.png',
        true,
        1
    ),
    (
        '00000000-0000-4000-8000-000000000004'::uuid,
        'Boomerang',
        'vehicle_rental',
        'https://boomerang.rent/catalog/?utm_source=MikePhuketAIBot',
        'Boomerang - надежный сервис аренды автомобилей и мотобайков на Пхукете. Доставка по всему острову.',
        'media/partners/boomerang.jpeg',
        true,
        1
    ),
    (
        '00000000-0000-4000-8000-000000000005'::uuid,
        'Mike eSIM',
        'esim',
        'https://t.me/Mike_esim_bot',
        '',
        'media/partners/esim.jpeg',
        true,
        1
    )
) AS seed (id, name, type_slug, referral_url, blurb, logo_path, is_active, sort_order)
JOIN partner_types AS partner_type ON partner_type.slug = seed.type_slug
-- Operators own every column after the first insert. Bundled logos only fill an
-- empty logo_path, so uploads from the admin panel survive deploys.
ON CONFLICT (id) DO UPDATE SET
    logo_path = EXCLUDED.logo_path
WHERE COALESCE(partners.logo_path, '') = '';

UPDATE partners
SET logo_path = 'media/partners/esim.jpeg'
WHERE partner_type_id = (SELECT id FROM partner_types WHERE slug = 'esim')
  AND COALESCE(logo_path, '') = '';

CREATE TABLE IF NOT EXISTS admin_users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS crm_users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('admin', 'manager')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS crm_companies (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name TEXT NOT NULL,
    blurb TEXT NOT NULL DEFAULT '',
    site TEXT NOT NULL DEFAULT '',
    advertiser_id UUID REFERENCES advertisers (id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

ALTER TABLE crm_companies ADD COLUMN IF NOT EXISTS blurb TEXT NOT NULL DEFAULT '';
ALTER TABLE crm_companies ADD COLUMN IF NOT EXISTS site TEXT NOT NULL DEFAULT '';
ALTER TABLE crm_companies ADD COLUMN IF NOT EXISTS advertiser_id UUID REFERENCES advertisers (id);
ALTER TABLE crm_companies ADD COLUMN IF NOT EXISTS category TEXT NOT NULL DEFAULT '';
ALTER TABLE crm_companies ADD COLUMN IF NOT EXISTS instagram TEXT NOT NULL DEFAULT '';
ALTER TABLE crm_companies ADD COLUMN IF NOT EXISTS address TEXT NOT NULL DEFAULT '';

CREATE TABLE IF NOT EXISTS crm_contacts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    company_id UUID NOT NULL UNIQUE REFERENCES crm_companies (id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    phone TEXT NOT NULL DEFAULT '',
    whatsapp TEXT NOT NULL DEFAULT '',
    telegram TEXT NOT NULL DEFAULT ''
);

ALTER TABLE crm_contacts ADD COLUMN IF NOT EXISTS phone TEXT NOT NULL DEFAULT '';
ALTER TABLE crm_contacts ADD COLUMN IF NOT EXISTS whatsapp TEXT NOT NULL DEFAULT '';
ALTER TABLE crm_contacts ADD COLUMN IF NOT EXISTS telegram TEXT NOT NULL DEFAULT '';
ALTER TABLE crm_contacts ADD COLUMN IF NOT EXISTS email TEXT NOT NULL DEFAULT '';
ALTER TABLE crm_contacts ADD COLUMN IF NOT EXISTS job_title TEXT NOT NULL DEFAULT '';
ALTER TABLE crm_contacts ADD COLUMN IF NOT EXISTS language TEXT NOT NULL DEFAULT '';

CREATE TABLE IF NOT EXISTS crm_packages (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name TEXT NOT NULL UNIQUE,
    regular_price INT,
    sort_order INT NOT NULL DEFAULT 0
);

INSERT INTO crm_packages (name, sort_order)
VALUES ('Basic', 10), ('Business', 20), ('Individual', 30)
ON CONFLICT (name) DO NOTHING;

CREATE TABLE IF NOT EXISTS crm_deals (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    company_id UUID NOT NULL REFERENCES crm_companies (id) ON DELETE CASCADE,
    owner_id UUID NOT NULL REFERENCES crm_users (id),
    stage TEXT NOT NULL DEFAULT 'Новый лид',
    package_id UUID REFERENCES crm_packages (id),
    regular_price INT,
    discount INT,
    final_price INT,
    currency TEXT NOT NULL DEFAULT 'THB',
    start_date DATE,
    end_date DATE,
    payment_status TEXT NOT NULL DEFAULT 'unpaid',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

ALTER TABLE crm_deals ADD COLUMN IF NOT EXISTS package_id UUID REFERENCES crm_packages (id);
ALTER TABLE crm_deals ADD COLUMN IF NOT EXISTS regular_price INT;
ALTER TABLE crm_deals ADD COLUMN IF NOT EXISTS discount INT;
ALTER TABLE crm_deals ADD COLUMN IF NOT EXISTS final_price INT;
ALTER TABLE crm_deals ADD COLUMN IF NOT EXISTS currency TEXT NOT NULL DEFAULT 'THB';
ALTER TABLE crm_deals ADD COLUMN IF NOT EXISTS start_date DATE;
ALTER TABLE crm_deals ADD COLUMN IF NOT EXISTS end_date DATE;
ALTER TABLE crm_deals ADD COLUMN IF NOT EXISTS payment_status TEXT NOT NULL DEFAULT 'unpaid';
ALTER TABLE crm_deals ADD COLUMN IF NOT EXISTS loss_reason TEXT;
ALTER TABLE crm_deals ADD COLUMN IF NOT EXISTS potential_amount INT;
ALTER TABLE crm_deals ADD COLUMN IF NOT EXISTS source TEXT NOT NULL DEFAULT '';

CREATE TABLE IF NOT EXISTS crm_activities (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    deal_id UUID NOT NULL REFERENCES crm_deals (id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    body TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS crm_stage_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    deal_id UUID NOT NULL REFERENCES crm_deals (id) ON DELETE CASCADE,
    stage TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS crm_tasks (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    deal_id UUID NOT NULL REFERENCES crm_deals (id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    due_at TIMESTAMPTZ NOT NULL,
    done_at TIMESTAMPTZ,
    kind TEXT NOT NULL DEFAULT 'next',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

ALTER TABLE users
    ADD COLUMN IF NOT EXISTS last_inbound_at TIMESTAMPTZ;

ALTER TABLE users
    ADD COLUMN IF NOT EXISTS follow_up_blocked_at TIMESTAMPTZ;

CREATE TABLE IF NOT EXISTS follow_up_jobs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('partner_topic', 'win_back', 'broadcast')),
    topic TEXT,
    scheduled_at TIMESTAMPTZ NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'claimed', 'sent', 'cancelled', 'failed')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    sent_at TIMESTAMPTZ,
    last_error TEXT
);

CREATE UNIQUE INDEX IF NOT EXISTS one_pending_partner_follow_up_per_user
    ON follow_up_jobs (user_id)
    WHERE status = 'pending' AND kind = 'partner_topic';

CREATE UNIQUE INDEX IF NOT EXISTS one_pending_win_back_per_user
    ON follow_up_jobs (user_id)
    WHERE status = 'pending' AND kind = 'win_back';

CREATE INDEX IF NOT EXISTS follow_up_jobs_due
    ON follow_up_jobs (status, scheduled_at)
    WHERE status = 'pending';

ALTER TABLE follow_up_jobs DROP CONSTRAINT IF EXISTS follow_up_jobs_kind_check;
ALTER TABLE follow_up_jobs ADD CONSTRAINT follow_up_jobs_kind_check
    CHECK (kind IN ('partner_topic', 'win_back', 'broadcast'));

CREATE TABLE IF NOT EXISTS partner_users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS partner_access (
    partner_user_id UUID NOT NULL REFERENCES partner_users (id) ON DELETE CASCADE,
    partner_id UUID NOT NULL REFERENCES partners (id) ON DELETE CASCADE,
    PRIMARY KEY (partner_user_id, partner_id)
);

CREATE TABLE IF NOT EXISTS partner_views (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    partner_id UUID NOT NULL REFERENCES partners (id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    token TEXT NOT NULL UNIQUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS partner_referral_clicks (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    view_id UUID NOT NULL REFERENCES partner_views (id) ON DELETE CASCADE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS place_categories (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    slug TEXT NOT NULL UNIQUE,
    label TEXT NOT NULL,
    sort_order INT NOT NULL DEFAULT 0
);

INSERT INTO place_categories (slug, label, sort_order)
SELECT seed.slug, seed.label, seed.sort_order
FROM (
    VALUES
        ('cafe', 'Кафе', 10),
        ('restaurant', 'Ресторан', 20),
        ('bar', 'Бар', 30),
        ('beach', 'Пляж', 40),
        ('shop', 'Магазин', 50)
) AS seed(slug, label, sort_order)
WHERE NOT EXISTS (SELECT 1 FROM place_categories);

INSERT INTO place_categories (slug, label, sort_order)
VALUES
    ('excursion', 'Экскурсии', 60),
    ('sight', 'Достопримечательности', 70),
    ('exchange', 'Обмен', 80),
    ('vehicle', 'Транспорт', 90)
ON CONFLICT (slug) DO NOTHING;

CREATE TABLE IF NOT EXISTS places (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name TEXT NOT NULL,
    category_id UUID NOT NULL REFERENCES place_categories (id) ON DELETE RESTRICT,
    partner_id UUID REFERENCES partners (id) ON DELETE RESTRICT,
    advertiser_id UUID REFERENCES advertisers (id) ON DELETE SET NULL,
    google_place_id TEXT UNIQUE,
    latitude DOUBLE PRECISION NOT NULL,
    longitude DOUBLE PRECISION NOT NULL,
    maps_url TEXT,
    blurb TEXT,
    is_active BOOLEAN NOT NULL DEFAULT true,
    mike_recommends BOOLEAN NOT NULL DEFAULT false,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

ALTER TABLE places ADD COLUMN IF NOT EXISTS advertiser_id UUID REFERENCES advertisers (id) ON DELETE SET NULL;
ALTER TABLE places ADD COLUMN IF NOT EXISTS maps_url TEXT;
ALTER TABLE places ADD COLUMN IF NOT EXISTS mike_recommends BOOLEAN NOT NULL DEFAULT false;
ALTER TABLE places ALTER COLUMN google_place_id DROP NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS places_maps_url_key ON places (maps_url);

CREATE TABLE IF NOT EXISTS place_assets (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    place_id UUID NOT NULL REFERENCES places (id) ON DELETE CASCADE,
    path TEXT NOT NULL,
    sort_order INT NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS place_favourites (
    user_id UUID NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    place_id UUID NOT NULL REFERENCES places (id) ON DELETE CASCADE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, place_id)
);

CREATE INDEX IF NOT EXISTS place_favourites_user_created
    ON place_favourites (user_id, created_at DESC);

CREATE TABLE IF NOT EXISTS partner_favourites (
    user_id UUID NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    partner_id UUID NOT NULL REFERENCES partners (id) ON DELETE CASCADE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, partner_id)
);

CREATE INDEX IF NOT EXISTS partner_favourites_user_created
    ON partner_favourites (user_id, created_at DESC);

CREATE TABLE IF NOT EXISTS advertiser_favourites (
    user_id UUID NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    advertiser_id UUID NOT NULL REFERENCES advertisers (id) ON DELETE CASCADE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, advertiser_id)
);

CREATE TABLE IF NOT EXISTS knowledge_base (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    partner_id UUID REFERENCES partners (id) ON DELETE CASCADE,
    place_id UUID REFERENCES places (id) ON DELETE CASCADE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT knowledge_base_one_target CHECK (
        (partner_id IS NOT NULL AND place_id IS NULL)
        OR (partner_id IS NULL AND place_id IS NOT NULL)
    )
);

ALTER TABLE knowledge_base ADD COLUMN IF NOT EXISTS place_id UUID REFERENCES places (id) ON DELETE CASCADE;
ALTER TABLE knowledge_base ALTER COLUMN partner_id DROP NOT NULL;

DO $$
BEGIN
    ALTER TABLE knowledge_base
        ADD CONSTRAINT knowledge_base_one_target CHECK (
            (partner_id IS NOT NULL AND place_id IS NULL)
            OR (partner_id IS NULL AND place_id IS NOT NULL)
        );
EXCEPTION
    WHEN duplicate_object THEN NULL;
END $$;

CREATE UNIQUE INDEX IF NOT EXISTS knowledge_base_partner_id_key
    ON knowledge_base (partner_id);

CREATE UNIQUE INDEX IF NOT EXISTS knowledge_base_place_id_key
    ON knowledge_base (place_id);

ALTER TABLE knowledge_base ADD COLUMN IF NOT EXISTS advertiser_id UUID REFERENCES advertisers (id) ON DELETE CASCADE;
ALTER TABLE knowledge_base DROP CONSTRAINT IF EXISTS knowledge_base_one_target;
ALTER TABLE knowledge_base ADD CONSTRAINT knowledge_base_one_target CHECK (
    (partner_id IS NOT NULL)::int
    + (place_id IS NOT NULL)::int
    + (advertiser_id IS NOT NULL)::int = 1
);
CREATE UNIQUE INDEX IF NOT EXISTS knowledge_base_advertiser_id_key
    ON knowledge_base (advertiser_id);

CREATE TABLE IF NOT EXISTS broadcasts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    text TEXT NOT NULL,
    scheduled_at TIMESTAMPTZ NOT NULL,
    status TEXT NOT NULL DEFAULT 'scheduled'
        CHECK (status IN ('scheduled', 'sent')),
    button_url TEXT,
    button_label TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS broadcast_lists (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS broadcast_list_messages (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    list_id UUID NOT NULL REFERENCES broadcast_lists (id) ON DELETE CASCADE,
    text TEXT NOT NULL,
    position INTEGER NOT NULL,
    button_url TEXT,
    button_label TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS interval_broadcasts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    list_id UUID NOT NULL REFERENCES broadcast_lists (id),
    scheduled_at TIMESTAMPTZ NOT NULL,
    interval_days INTEGER NOT NULL,
    last_message_id UUID,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

ALTER TABLE interval_broadcasts
    ADD COLUMN IF NOT EXISTS last_message_id UUID;

CREATE TABLE IF NOT EXISTS place_map_opens (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    partner_id UUID NOT NULL REFERENCES partners (id) ON DELETE CASCADE,
    place_id UUID REFERENCES places (id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS place_map_opens_partner
    ON place_map_opens (partner_id);

CREATE TABLE IF NOT EXISTS guest_sessions (
    guest_id TEXT PRIMARY KEY,
    token_hash TEXT NOT NULL UNIQUE,
    lead_ready BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

ALTER TABLE guest_sessions
    ADD COLUMN IF NOT EXISTS lead_ready BOOLEAN NOT NULL DEFAULT FALSE;

CREATE TABLE IF NOT EXISTS guest_property_receipts (
    guest_id TEXT NOT NULL REFERENCES guest_sessions(guest_id) ON DELETE CASCADE,
    request_id TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (guest_id, request_id)
);

CREATE TABLE IF NOT EXISTS collections (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    title TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    cover_path TEXT,
    status TEXT NOT NULL DEFAULT 'draft'
        CHECK (status IN ('draft', 'published', 'archived')),
    is_featured BOOLEAN NOT NULL DEFAULT false,
    interests TEXT[] NOT NULL DEFAULT '{}',
    sort_order INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS collections_status_sort
    ON collections (status, sort_order, id);

CREATE TABLE IF NOT EXISTS collection_places (
    collection_id UUID NOT NULL REFERENCES collections (id) ON DELETE CASCADE,
    place_id UUID NOT NULL REFERENCES places (id) ON DELETE RESTRICT,
    sort_order INTEGER NOT NULL,
    PRIMARY KEY (collection_id, place_id)
);

CREATE INDEX IF NOT EXISTS collection_places_place
    ON collection_places (place_id);

CREATE INDEX IF NOT EXISTS collection_places_collection_sort
    ON collection_places (collection_id, sort_order);

-- pgvector is optional: current staging/production images may not ship it yet.
DO $$
BEGIN
    CREATE EXTENSION IF NOT EXISTS vector;
EXCEPTION
    WHEN OTHERS THEN
        RAISE NOTICE 'pgvector is unavailable; lexical retrieval fallback will be used';
END $$;

CREATE TABLE IF NOT EXISTS search_documents (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    source_type TEXT NOT NULL
        CHECK (source_type IN (
            'knowledge_base_place',
            'knowledge_base_partner',
            'knowledge_base_advertiser',
            'catalogue_place'
        )),
    source_id UUID NOT NULL,
    knowledge_base_id UUID REFERENCES knowledge_base (id) ON DELETE SET NULL,
    searchable_text TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    embedding_model TEXT,
    embedding_status TEXT NOT NULL DEFAULT 'pending'
        CHECK (embedding_status IN ('pending', 'indexed', 'failed')),
    embedding_error TEXT,
    indexed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (source_type, source_id)
);

CREATE INDEX IF NOT EXISTS search_documents_source
    ON search_documents (source_type, source_id);

CREATE INDEX IF NOT EXISTS search_documents_status
    ON search_documents (embedding_status);

CREATE INDEX IF NOT EXISTS search_documents_kb
    ON search_documents (knowledge_base_id);

CREATE INDEX IF NOT EXISTS search_documents_fts
    ON search_documents
    USING GIN (to_tsvector('simple', searchable_text));
