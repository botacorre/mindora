-- Mindora SQLite schema generated from migrations. No account or wellbeing records.

CREATE TABLE "auth_group" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "name" varchar(150) NOT NULL UNIQUE);

CREATE TABLE "auth_group_permissions" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "group_id" integer NOT NULL REFERENCES "auth_group" ("id") DEFERRABLE INITIALLY DEFERRED, "permission_id" integer NOT NULL REFERENCES "auth_permission" ("id") DEFERRABLE INITIALLY DEFERRED);

CREATE TABLE "auth_permission" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "content_type_id" integer NOT NULL REFERENCES "django_content_type" ("id") DEFERRABLE INITIALLY DEFERRED, "codename" varchar(100) NOT NULL, "name" varchar(255) NOT NULL);

CREATE TABLE "auth_user" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "password" varchar(128) NOT NULL, "last_login" datetime NULL, "is_superuser" bool NOT NULL, "username" varchar(150) NOT NULL UNIQUE, "last_name" varchar(150) NOT NULL, "email" varchar(254) NOT NULL, "is_staff" bool NOT NULL, "is_active" bool NOT NULL, "date_joined" datetime NOT NULL, "first_name" varchar(150) NOT NULL);

CREATE TABLE "auth_user_groups" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "user_id" integer NOT NULL REFERENCES "auth_user" ("id") DEFERRABLE INITIALLY DEFERRED, "group_id" integer NOT NULL REFERENCES "auth_group" ("id") DEFERRABLE INITIALLY DEFERRED);

CREATE TABLE "auth_user_user_permissions" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "user_id" integer NOT NULL REFERENCES "auth_user" ("id") DEFERRABLE INITIALLY DEFERRED, "permission_id" integer NOT NULL REFERENCES "auth_permission" ("id") DEFERRABLE INITIALLY DEFERRED);

CREATE TABLE "django_admin_log" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "object_id" text NULL, "object_repr" varchar(200) NOT NULL, "action_flag" smallint unsigned NOT NULL CHECK ("action_flag" >= 0), "change_message" text NOT NULL, "content_type_id" integer NULL REFERENCES "django_content_type" ("id") DEFERRABLE INITIALLY DEFERRED, "user_id" integer NOT NULL REFERENCES "auth_user" ("id") DEFERRABLE INITIALLY DEFERRED, "action_time" datetime NOT NULL);

CREATE TABLE "django_content_type" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "app_label" varchar(100) NOT NULL, "model" varchar(100) NOT NULL);

CREATE TABLE "django_migrations" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "app" varchar(255) NOT NULL, "name" varchar(255) NOT NULL, "applied" datetime NOT NULL);

CREATE TABLE "django_session" ("session_key" varchar(40) NOT NULL PRIMARY KEY, "session_data" text NOT NULL, "expire_date" datetime NOT NULL);

CREATE TABLE "support_careappointment" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "request_version" datetime NOT NULL, "mode" varchar(10) NOT NULL, "starts_at" datetime NOT NULL, "location" varchar(240) NOT NULL, "video_url" varchar(200) NOT NULL, "status" varchar(10) NOT NULL, "created_at" datetime NOT NULL, "connection_id" bigint NOT NULL REFERENCES "support_careconnection" ("id") DEFERRABLE INITIALLY DEFERRED);

CREATE TABLE "support_careconnection" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "status" varchar(10) NOT NULL, "checkin_sharing_consent" bool NOT NULL, "requested_at" datetime NOT NULL, "updated_at" datetime NOT NULL, "member_id" integer NOT NULL REFERENCES "auth_user" ("id") DEFERRABLE INITIALLY DEFERRED, "psychologist_id" integer NOT NULL REFERENCES "auth_user" ("id") DEFERRABLE INITIALLY DEFERRED, "reviewed_through" datetime NULL, "suggested_resource" varchar(24) NOT NULL, "member_read_message_id" bigint unsigned NOT NULL CHECK ("member_read_message_id" >= 0), "psychologist_read_message_id" bigint unsigned NOT NULL CHECK ("psychologist_read_message_id" >= 0), "priority_request" bool NOT NULL, "shared_at" datetime NULL, "shared_week_start" date NULL, CONSTRAINT "one_care_connection_per_pair" UNIQUE ("member_id", "psychologist_id"));

CREATE TABLE "support_caremessage" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "body" text NOT NULL, "submission_id" char(32) NOT NULL, "created_at" datetime NOT NULL, "connection_id" bigint NOT NULL REFERENCES "support_careconnection" ("id") DEFERRABLE INITIALLY DEFERRED, "sender_id" integer NOT NULL REFERENCES "auth_user" ("id") DEFERRABLE INITIALLY DEFERRED, CONSTRAINT "unique_care_message_submission" UNIQUE ("connection_id", "sender_id", "submission_id"));

CREATE TABLE "support_communitypost" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "alias" varchar(32) NOT NULL, "body" varchar(700) NOT NULL, "status" varchar(10) NOT NULL, "created_at" datetime NOT NULL, "user_id" integer NOT NULL REFERENCES "auth_user" ("id") DEFERRABLE INITIALLY DEFERRED);

CREATE TABLE "support_communityreport" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "reason" varchar(180) NOT NULL, "created_at" datetime NOT NULL, "post_id" bigint NOT NULL REFERENCES "support_communitypost" ("id") DEFERRABLE INITIALLY DEFERRED, "reporter_id" integer NOT NULL REFERENCES "auth_user" ("id") DEFERRABLE INITIALLY DEFERRED, CONSTRAINT "one_report_per_post_user" UNIQUE ("post_id", "reporter_id"));

CREATE TABLE "support_journalentry" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "title" varchar(120) NOT NULL, "body" text NOT NULL, "created_at" datetime NOT NULL, "updated_at" datetime NOT NULL, "user_id" integer NOT NULL REFERENCES "auth_user" ("id") DEFERRABLE INITIALLY DEFERRED);

CREATE TABLE "support_professionalphoto" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "jpeg" BLOB NOT NULL, "profile_id" bigint NOT NULL UNIQUE REFERENCES "support_userprofile" ("id") DEFERRABLE INITIALLY DEFERRED);

CREATE TABLE "support_qualificationdocument" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "title" varchar(90) NOT NULL, "file_type" varchar(5) NOT NULL, "contents" BLOB NOT NULL, "created_at" datetime NOT NULL, "profile_id" bigint NOT NULL REFERENCES "support_userprofile" ("id") DEFERRABLE INITIALLY DEFERRED);

CREATE TABLE "support_recoveryactivity" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "activity" varchar(20) NOT NULL, "minutes" smallint unsigned NOT NULL CHECK ("minutes" >= 0), "completed_at" datetime NOT NULL, "user_id" integer NOT NULL REFERENCES "auth_user" ("id") DEFERRABLE INITIALLY DEFERRED, "garden_day" date NULL, CONSTRAINT "one_garden_step_per_activity_day" UNIQUE ("user_id", "activity", "garden_day"));

CREATE TABLE "support_researchconclusion" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "public_id" char(32) NOT NULL UNIQUE, "body" text NOT NULL, "theme" varchar(20) NOT NULL, "request_version" datetime NOT NULL, "status" varchar(10) NOT NULL, "created_at" datetime NOT NULL, "decided_at" datetime NULL, "connection_id" bigint NOT NULL REFERENCES "support_careconnection" ("id") DEFERRABLE INITIALLY DEFERRED);

CREATE TABLE "support_userprofile" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "role" varchar(24) NOT NULL, "credential_reference" varchar(120) NOT NULL, "credential_verified" bool NOT NULL, "specialties" varchar(240) NOT NULL, "public_bio" text NOT NULL, "contact_instructions" varchar(300) NOT NULL, "user_id" integer NOT NULL UNIQUE REFERENCES "auth_user" ("id") DEFERRABLE INITIALLY DEFERRED, "research_consent_at" datetime NULL, "research_history_consent_at" datetime NULL, "experience_years" smallint unsigned NULL CHECK ("experience_years" >= 0), "phone" varchar(30) NOT NULL, "priority_assigned" bool NOT NULL, "priority_requested" bool NOT NULL, "privacy_accepted_at" datetime NULL, "privacy_version" varchar(20) NOT NULL, "publish_email" bool NOT NULL, "publish_phone" bool NOT NULL, "qualification_summary" varchar(240) NOT NULL);

CREATE TABLE "support_weeklycheckin" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "week_start" date NOT NULL, "mood" smallint unsigned NULL CHECK ("mood" >= 0), "stress" smallint unsigned NULL CHECK ("stress" >= 0), "exhaustion" smallint unsigned NULL CHECK ("exhaustion" >= 0), "created_at" datetime NOT NULL, "updated_at" datetime NOT NULL, "user_id" integer NOT NULL REFERENCES "auth_user" ("id") DEFERRABLE INITIALLY DEFERRED, "detachment" smallint unsigned NULL CHECK ("detachment" >= 0), "efficacy" smallint unsigned NULL CHECK ("efficacy" >= 0), CONSTRAINT "one_checkin_per_user_week" UNIQUE ("user_id", "week_start"));

CREATE TABLE "support_workloadentry" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "shift_date" date NOT NULL, "shift_type" varchar(8) NOT NULL, "duration_hours" smallint unsigned NOT NULL CHECK ("duration_hours" >= 0), "perceived_load" smallint unsigned NOT NULL CHECK ("perceived_load" >= 0), "consecutive_shifts" smallint unsigned NOT NULL CHECK ("consecutive_shifts" >= 0), "created_at" datetime NOT NULL, "user_id" integer NOT NULL REFERENCES "auth_user" ("id") DEFERRABLE INITIALLY DEFERRED);

CREATE INDEX "auth_group_permissions_group_id_b120cbf9" ON "auth_group_permissions" ("group_id");

CREATE UNIQUE INDEX "auth_group_permissions_group_id_permission_id_0cd325b0_uniq" ON "auth_group_permissions" ("group_id", "permission_id");

CREATE INDEX "auth_group_permissions_permission_id_84c5c92e" ON "auth_group_permissions" ("permission_id");

CREATE INDEX "auth_permission_content_type_id_2f476e4b" ON "auth_permission" ("content_type_id");

CREATE UNIQUE INDEX "auth_permission_content_type_id_codename_01ab375a_uniq" ON "auth_permission" ("content_type_id", "codename");

CREATE INDEX "auth_user_groups_group_id_97559544" ON "auth_user_groups" ("group_id");

CREATE INDEX "auth_user_groups_user_id_6a12ed8b" ON "auth_user_groups" ("user_id");

CREATE UNIQUE INDEX "auth_user_groups_user_id_group_id_94350c0c_uniq" ON "auth_user_groups" ("user_id", "group_id");

CREATE INDEX "auth_user_user_permissions_permission_id_1fbb5f2c" ON "auth_user_user_permissions" ("permission_id");

CREATE INDEX "auth_user_user_permissions_user_id_a95ead1b" ON "auth_user_user_permissions" ("user_id");

CREATE UNIQUE INDEX "auth_user_user_permissions_user_id_permission_id_14a6b632_uniq" ON "auth_user_user_permissions" ("user_id", "permission_id");

CREATE INDEX "django_admin_log_content_type_id_c4bce8eb" ON "django_admin_log" ("content_type_id");

CREATE INDEX "django_admin_log_user_id_c564eba6" ON "django_admin_log" ("user_id");

CREATE UNIQUE INDEX "django_content_type_app_label_model_76bd3d3b_uniq" ON "django_content_type" ("app_label", "model");

CREATE INDEX "django_session_expire_date_a5c62663" ON "django_session" ("expire_date");

CREATE UNIQUE INDEX "one_priority_psychologist" ON "support_userprofile" ("priority_assigned") WHERE "priority_assigned";

CREATE INDEX "support_careappointment_connection_id_60236c1e" ON "support_careappointment" ("connection_id");

CREATE INDEX "support_careconnection_member_id_9f6eb1e6" ON "support_careconnection" ("member_id");

CREATE INDEX "support_careconnection_psychologist_id_0c00a92f" ON "support_careconnection" ("psychologist_id");

CREATE INDEX "support_caremessage_connection_id_cae0eea1" ON "support_caremessage" ("connection_id");

CREATE INDEX "support_caremessage_sender_id_7cdf3c20" ON "support_caremessage" ("sender_id");

CREATE INDEX "support_communitypost_user_id_c5405a70" ON "support_communitypost" ("user_id");

CREATE INDEX "support_communityreport_post_id_3344852a" ON "support_communityreport" ("post_id");

CREATE INDEX "support_communityreport_reporter_id_d30b6fac" ON "support_communityreport" ("reporter_id");

CREATE INDEX "support_journalentry_user_id_6e803e75" ON "support_journalentry" ("user_id");

CREATE INDEX "support_qualificationdocument_profile_id_2e989179" ON "support_qualificationdocument" ("profile_id");

CREATE INDEX "support_recoveryactivity_user_id_ac4c3797" ON "support_recoveryactivity" ("user_id");

CREATE INDEX "support_researchconclusion_connection_id_fa033c95" ON "support_researchconclusion" ("connection_id");

CREATE INDEX "support_weeklycheckin_user_id_88bf278a" ON "support_weeklycheckin" ("user_id");

CREATE INDEX "support_workloadentry_user_id_56001c99" ON "support_workloadentry" ("user_id");

CREATE UNIQUE INDEX "unique_open_appointment" ON "support_careappointment" ("connection_id", "request_version", "starts_at") WHERE "status" IN ('proposed', 'accepted');
