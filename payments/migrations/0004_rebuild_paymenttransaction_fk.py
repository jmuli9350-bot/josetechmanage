from django.db import migrations


def rebuild_paymenttransaction_fk(apps, schema_editor):
    if schema_editor.connection.vendor != 'sqlite':
        return

    with schema_editor.connection.cursor() as cursor:
        cursor.execute('PRAGMA foreign_keys = OFF;')
        cursor.execute('''
            CREATE TABLE payments_paymenttransaction_new (
                id integer NOT NULL PRIMARY KEY AUTOINCREMENT,
                amount decimal NOT NULL,
                phone varchar(15) NOT NULL,
                reference varchar(50) NOT NULL,
                status varchar(20) NOT NULL,
                transaction_id varchar(100) NOT NULL,
                created_at datetime NOT NULL,
                school_id bigint NOT NULL REFERENCES school_school(id) DEFERRABLE INITIALLY DEFERRED,
                student_id bigint NOT NULL REFERENCES school_user(id) DEFERRABLE INITIALLY DEFERRED
            );
        ''')
        cursor.execute('''
            INSERT INTO payments_paymenttransaction_new
            (id, amount, phone, reference, status, transaction_id, created_at, school_id, student_id)
            SELECT id, amount, phone, reference, status, transaction_id, created_at, school_id, student_id
            FROM payments_paymenttransaction;
        ''')
        cursor.execute('DROP TABLE payments_paymenttransaction;')
        cursor.execute('ALTER TABLE payments_paymenttransaction_new RENAME TO payments_paymenttransaction;')
        cursor.execute('PRAGMA foreign_keys = ON;')


def reverse_rebuild_paymenttransaction_fk(apps, schema_editor):
    if schema_editor.connection.vendor != 'sqlite':
        return

    with schema_editor.connection.cursor() as cursor:
        cursor.execute('PRAGMA foreign_keys = OFF;')
        cursor.execute('''
            CREATE TABLE payments_paymenttransaction_old (
                id integer NOT NULL PRIMARY KEY AUTOINCREMENT,
                amount decimal NOT NULL,
                phone varchar(15) NOT NULL,
                reference varchar(50) NOT NULL,
                status varchar(20) NOT NULL,
                transaction_id varchar(100) NOT NULL,
                created_at datetime NOT NULL,
                school_id bigint NOT NULL REFERENCES schools_school(id) DEFERRABLE INITIALLY DEFERRED,
                student_id bigint NOT NULL REFERENCES school_user(id) DEFERRABLE INITIALLY DEFERRED
            );
        ''')
        cursor.execute('''
            INSERT INTO payments_paymenttransaction_old
            (id, amount, phone, reference, status, transaction_id, created_at, school_id, student_id)
            SELECT id, amount, phone, reference, status, transaction_id, created_at, school_id, student_id
            FROM payments_paymenttransaction;
        ''')
        cursor.execute('DROP TABLE payments_paymenttransaction;')
        cursor.execute('ALTER TABLE payments_paymenttransaction_old RENAME TO payments_paymenttransaction;')
        cursor.execute('PRAGMA foreign_keys = ON;')


class Migration(migrations.Migration):

    dependencies = [
        ('payments', '0003_alter_paymenttransaction_school_fk'),
        ('school', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(rebuild_paymenttransaction_fk, reverse_rebuild_paymenttransaction_fk),
    ]
