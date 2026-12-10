ALTER TABLE rules ADD COLUMN beneficiary_id TEXT REFERENCES beneficiaries(id) ON DELETE SET NULL;
