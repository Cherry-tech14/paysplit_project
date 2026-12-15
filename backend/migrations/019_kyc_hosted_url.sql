-- Keep the validated hosted verification URL so a fresh page load or mobile resume can reopen it.
ALTER TABLE kyc_checks ADD COLUMN hosted_url TEXT;
