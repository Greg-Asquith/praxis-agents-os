# apps/api/alembic/versions/core/0099_guard_empty_tenant_settings.py

"""Makes tenant policies treat an empty tenant setting as unset.

Revision ID: core_0099
Revises: core_0098

A transaction-local setting reads back as an empty string, not NULL, in later
transactions on the same connection. Policies that cast it straight to uuid then
raise "invalid input syntax for type uuid" on a pooled connection whenever a
transaction sets only one of the workspace and user IDs. Later policies already
wrap the setting in NULLIF; this rewrites the earlier ones to match, so an empty
setting matches no row.
"""

import sqlalchemy as sa

from alembic import op

revision = "core_0099"
down_revision = "core_0098"
branch_labels = None
depends_on = None

# Policies are rewritten from the catalogue, so each keeps its command, roles, and
# every other condition. The pattern is how Postgres prints the unguarded cast.
_REWRITE_POLICIES = r"""
DO $migration$
DECLARE
    unguarded constant text :=
        $pattern$\(current_setting\('(app\.current_(workspace|user)_id)'::text, true\)\)::uuid$pattern$;
    guarded constant text :=
        $replacement$NULLIF(current_setting('\1', true), '')::uuid$replacement$;
    policy record;
    statement text;
BEGIN
    FOR policy IN
        SELECT schemaname, tablename, policyname, qual, with_check
        FROM pg_policies
        WHERE schemaname IN ('public', 'app')
          AND (qual ~ unguarded OR with_check ~ unguarded)
    LOOP
        statement := format(
            'ALTER POLICY %I ON %I.%I', policy.policyname, policy.schemaname, policy.tablename
        );
        IF policy.qual IS NOT NULL THEN
            statement := statement
                || ' USING (' || regexp_replace(policy.qual, unguarded, guarded, 'g') || ')';
        END IF;
        IF policy.with_check IS NOT NULL THEN
            statement := statement
                || ' WITH CHECK ('
                || regexp_replace(policy.with_check, unguarded, guarded, 'g') || ')';
        END IF;
        EXECUTE statement;
    END LOOP;
END
$migration$;
"""


def upgrade() -> None:
    op.execute(sa.text(_REWRITE_POLICIES))


def downgrade() -> None:
    # The guarded cast allows and denies the same rows wherever the unguarded one
    # didn't raise, so the policies stay as they are.
    pass
