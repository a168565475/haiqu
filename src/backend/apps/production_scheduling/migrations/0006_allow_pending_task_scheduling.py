from django.db import migrations


def schedule_guard(status_condition):
    return f"""
        CREATE OR REPLACE FUNCTION ps_validate_schedule_row() RETURNS trigger AS $$
        BEGIN
            IF NEW.record_status = 'ACTIVE' THEN
                PERFORM 1 FROM production_task WHERE id = NEW.production_task_id
                    AND archived_at IS NULL AND {status_condition} FOR KEY SHARE;
                IF NOT FOUND THEN
                    RAISE EXCEPTION 'production task cannot be scheduled in its current state' USING ERRCODE = '23514';
                END IF;
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
    """


class Migration(migrations.Migration):
    dependencies = [
        ('production_scheduling', '0005_backfill_scheduled_tasks_in_production'),
        ('production_tasks', '0025_pending_inspection_label'),
    ]
    operations = [
        migrations.RunSQL(schedule_guard("status IN ('PENDING_VALIDATION', 'READY')"), schedule_guard("status = 'READY'")),
    ]
