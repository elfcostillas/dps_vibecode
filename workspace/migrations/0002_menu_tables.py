from django.db import migrations, models


CREATE_MENU_MAIN_SQL = """
CREATE TABLE IF NOT EXISTS `menu_main` (
    `id` int(11) NOT NULL AUTO_INCREMENT,
    `description` varchar(64) DEFAULT NULL,
    `href` varchar(128) DEFAULT NULL,
    `icon` varchar(32) DEFAULT NULL,
    `isActive` varchar(12) DEFAULT 'false',
    PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
"""

CREATE_MENU_SUB_SQL = """
CREATE TABLE IF NOT EXISTS `menu_sub` (
    `id` int(11) NOT NULL AUTO_INCREMENT,
    `main_id` int(11) DEFAULT NULL,
    `description` varchar(64) DEFAULT NULL,
    `href` varchar(128) DEFAULT NULL,
    `icon` varchar(32) DEFAULT NULL,
    PRIMARY KEY (`id`),
    KEY `menu_sub_main_id` (`main_id`),
    CONSTRAINT `menu_sub_main_id_fk`
        FOREIGN KEY (`main_id`) REFERENCES `menu_main` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
"""


class Migration(migrations.Migration):

    dependencies = [
        ('workspace', '0001_initial'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.CreateModel(
                    name='MenuMain',
                    fields=[
                        ('id', models.AutoField(primary_key=True, serialize=False)),
                        ('description', models.CharField(blank=True, max_length=64, null=True)),
                        ('href', models.CharField(blank=True, max_length=128, null=True)),
                        ('icon', models.CharField(blank=True, max_length=32, null=True)),
                        ('is_active', models.CharField(blank=True, db_column='isActive', default='false', max_length=12, null=True)),
                    ],
                    options={
                        'verbose_name': 'Main menu',
                        'verbose_name_plural': 'Main menus',
                        'db_table': 'menu_main',
                        'ordering': ['id'],
                        'managed': False,
                    },
                ),
                migrations.CreateModel(
                    name='MenuSub',
                    fields=[
                        ('id', models.AutoField(primary_key=True, serialize=False)),
                        ('description', models.CharField(blank=True, max_length=64, null=True)),
                        ('href', models.CharField(blank=True, max_length=128, null=True)),
                        ('icon', models.CharField(blank=True, max_length=32, null=True)),
                        ('main', models.ForeignKey(blank=True, db_column='main_id', null=True, on_delete=models.DO_NOTHING, related_name='subs', to='workspace.menumain')),
                    ],
                    options={
                        'verbose_name': 'Sub menu',
                        'verbose_name_plural': 'Sub menus',
                        'db_table': 'menu_sub',
                        'ordering': ['id'],
                        'managed': False,
                    },
                ),
            ],
            database_operations=[
                migrations.RunSQL(
                    sql=[CREATE_MENU_MAIN_SQL, CREATE_MENU_SUB_SQL],
                    reverse_sql=migrations.RunSQL.noop,
                ),
            ],
        ),
    ]
