"""Allow irregular proposals and enforce immutable child ancestry."""

from alembic import op

revision = "0007_irregular_stock"
down_revision = "0006_completions"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        ALTER TABLE remnant_proposals DROP CONSTRAINT remnant_proposals_algorithm_check,
        ADD CONSTRAINT remnant_proposals_algorithm_check
        CHECK (algorithm IN ('shelf_baseline_v1','contour_candidate_v1','contour_stock_v2'))
    """)
    op.execute("""
        CREATE FUNCTION protect_stock_lineage() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP='UPDATE' THEN
                IF OLD.status='consumed' AND NEW.status<>'consumed' THEN
                    RAISE EXCEPTION 'Consumed stock cannot be reopened';
                END IF;
                IF ROW(OLD.geometry_kind, OLD.geometry, OLD.polygon_area_mm2, OLD.material_id,
                       OLD.width_mm, OLD.height_mm, OLD.parent_stock_id, OLD.originating_run_id, OLD.completion_id)
                    IS DISTINCT FROM
                    ROW(NEW.geometry_kind, NEW.geometry, NEW.polygon_area_mm2, NEW.material_id,
                       NEW.width_mm, NEW.height_mm, NEW.parent_stock_id, NEW.originating_run_id, NEW.completion_id)
                    AND (OLD.geometry_kind='polygon' OR NEW.geometry_kind='polygon') THEN
                    RAISE EXCEPTION 'Confirmed stock geometry and ancestry are immutable';
                END IF;
            ELSIF NEW.geometry_kind='polygon' THEN
                PERFORM 1 FROM stock_completions c JOIN stock parent ON parent.id=c.parent_stock_id
                WHERE c.id=NEW.completion_id AND c.parent_stock_id=NEW.parent_stock_id
                  AND c.run_id=NEW.originating_run_id AND parent.material_id=NEW.material_id
                  AND parent.status='available' AND parent.revision=c.parent_revision
                  AND EXISTS (SELECT 1 FROM jsonb_array_elements(c.retained) piece
                              WHERE piece->>'stock_id'=NEW.id::text);
                IF NOT FOUND THEN RAISE EXCEPTION 'Confirmed child requires its existing parent and completion'; END IF;
            END IF;
            RETURN NEW;
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER stock_lineage_immutable BEFORE INSERT OR UPDATE ON stock
        FOR EACH ROW EXECUTE FUNCTION protect_stock_lineage()
    """)


def downgrade():
    op.execute("""
        ALTER TABLE remnant_proposals DROP CONSTRAINT remnant_proposals_algorithm_check,
        ADD CONSTRAINT remnant_proposals_algorithm_check
        CHECK (algorithm IN ('shelf_baseline_v1','contour_candidate_v1'))
    """)
    op.execute("DROP TRIGGER stock_lineage_immutable ON stock")
    op.execute("DROP FUNCTION protect_stock_lineage()")
