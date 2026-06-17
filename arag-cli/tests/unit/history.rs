use arag_cli::history::{days_since_epoch, export_md, rfc3339_to_epoch, HistoryEntry};

#[test]
fn test_rfc3339_to_epoch_known() {
    // 2026-04-18T10:23:11Z
    let epoch = rfc3339_to_epoch("2026-04-18T10:23:11Z");
    assert!(epoch > 1_700_000_000, "got {epoch}");
}

#[test]
fn test_days_since_epoch_1970() {
    assert_eq!(days_since_epoch(1970, 1, 1), 0);
}

#[test]
fn test_days_since_epoch_2000() {
    // 2000-01-01: 30 years, counting leap years
    let days = days_since_epoch(2000, 1, 1);
    assert!(days > 10000 && days < 11000, "got {days}");
}

#[test]
fn test_export_md_empty() {
    let md = export_md(&[]);
    assert!(md.contains("| # |"));
}
