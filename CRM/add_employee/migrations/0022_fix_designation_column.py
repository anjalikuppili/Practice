from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('add_employee', '0021_employee_designation_name'),
    ]

    operations = [

        # 1️⃣ Drop FK on designation_id dynamically (works even if FK name is random)
        migrations.RunSQL(
            sql="""
            SET @fk := (
                SELECT CONSTRAINT_NAME
                FROM information_schema.KEY_COLUMN_USAGE
                WHERE TABLE_SCHEMA = DATABASE()
                  AND TABLE_NAME = 'add_employee_employee'
                  AND COLUMN_NAME = 'designation_id'
                  AND REFERENCED_TABLE_NAME IS NOT NULL
                LIMIT 1
            );

            SET @sql := IF(
                @fk IS NOT NULL,
                CONCAT('ALTER TABLE add_employee_employee DROP FOREIGN KEY ', @fk, ';'),
                'SELECT 1;'
            );

            PREPARE stmt FROM @sql;
            EXECUTE stmt;
            DEALLOCATE PREPARE stmt;
            """,
            reverse_sql=migrations.RunSQL.noop,
        ),

        # 2️⃣ Drop designation_id column if exists
        migrations.RunSQL(
            sql="""
            SET @exists := (
                SELECT COUNT(*)
                FROM information_schema.COLUMNS
                WHERE TABLE_SCHEMA = DATABASE()
                  AND TABLE_NAME = 'add_employee_employee'
                  AND COLUMN_NAME = 'designation_id'
            );

            SET @sql := IF(
                @exists > 0,
                'ALTER TABLE add_employee_employee DROP COLUMN designation_id;',
                'SELECT 1;'
            );

            PREPARE stmt FROM @sql;
            EXECUTE stmt;
            DEALLOCATE PREPARE stmt;
            """,
            reverse_sql=migrations.RunSQL.noop,
        ),

        # 3️⃣ Drop designation_text column if exists
        migrations.RunSQL(
            sql="""
            SET @exists := (
                SELECT COUNT(*)
                FROM information_schema.COLUMNS
                WHERE TABLE_SCHEMA = DATABASE()
                  AND TABLE_NAME = 'add_employee_employee'
                  AND COLUMN_NAME = 'designation_text'
            );

            SET @sql := IF(
                @exists > 0,
                'ALTER TABLE add_employee_employee DROP COLUMN designation_text;',
                'SELECT 1;'
            );

            PREPARE stmt FROM @sql;
            EXECUTE stmt;
            DEALLOCATE PREPARE stmt;
            """,
            reverse_sql=migrations.RunSQL.noop,
        ),

        # 4️⃣ Add designation column if missing
        migrations.RunSQL(
            sql="""
            SET @exists := (
                SELECT COUNT(*)
                FROM information_schema.COLUMNS
                WHERE TABLE_SCHEMA = DATABASE()
                  AND TABLE_NAME = 'add_employee_employee'
                  AND COLUMN_NAME = 'designation'
            );

            SET @sql := IF(
                @exists = 0,
                'ALTER TABLE add_employee_employee ADD COLUMN designation VARCHAR(100) NULL;',
                'SELECT 1;'
            );

            PREPARE stmt FROM @sql;
            EXECUTE stmt;
            DEALLOCATE PREPARE stmt;
            """,
            reverse_sql=migrations.RunSQL.noop,
        ),
    ]
