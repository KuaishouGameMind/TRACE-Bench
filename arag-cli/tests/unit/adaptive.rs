use arag_cli::search::adaptive::{
    apply_personalization, compute_factors, load_config, PersonalizationConfig,
    PersonalizationFactors,
};

#[test]
fn test_default_config() {
    let cfg = PersonalizationConfig::default();
    assert!(cfg.enabled);
    assert_eq!(cfg.alpha_hot, 0.1);
    assert_eq!(cfg.beta_stale, 0.05);
    assert_eq!(cfg.k_rrf, 60.0);
    assert_eq!(cfg.bm25_weight, 0.4);
    assert_eq!(cfg.sem_weight, 0.6);
    assert!((cfg.bm25_weight + cfg.sem_weight - 1.0).abs() < 1e-9);
}

#[test]
fn test_compute_factors_hot_boost() {
    let cfg = PersonalizationConfig::default();
    let factors = compute_factors(&cfg, 0.0, 0.0);
    assert!(
        (factors.hot_boost - 1.0).abs() < 1e-9,
        "boost should be 1.0 when hot_score=0"
    );

    let factors_hot = compute_factors(&cfg, 10.0, 0.0);
    assert!(factors_hot.hot_boost > 1.0, "boost should be >1.0 when hot_score>0");
}

#[test]
fn test_compute_factors_staleness() {
    let cfg = PersonalizationConfig::default();
    let factors_fresh = compute_factors(&cfg, 0.0, 0.0);
    assert!(
        (factors_fresh.staleness_penalty - 1.0).abs() < 1e-9,
        "penalty should be 1.0 when staleness=0"
    );

    let factors_stale = compute_factors(&cfg, 0.0, 180.0);
    let expected = 1.0 - cfg.beta_stale;
    assert!((factors_stale.staleness_penalty - expected).abs() < 1e-9);

    let factors_very = compute_factors(&cfg, 0.0, 9999.0);
    assert!(
        (factors_very.staleness_penalty - (1.0 - cfg.beta_stale)).abs() < 1e-9,
        "staleness should cap at 1.0"
    );
}

#[test]
fn test_apply_personalization() {
    let factors = PersonalizationFactors {
        hot_boost: 1.2,
        staleness_penalty: 0.95,
    };
    let result = apply_personalization(1.0, &factors);
    assert!((result - 1.2 * 0.95).abs() < 1e-9);

    let factors_neutral = PersonalizationFactors {
        hot_boost: 1.0,
        staleness_penalty: 1.0,
    };
    let result_neutral = apply_personalization(0.5, &factors_neutral);
    assert!((result_neutral - 0.5).abs() < 1e-9);
}

#[test]
fn test_load_config_missing_file() {
    let cfg = load_config("/nonexistent/path/for/test");
    assert_eq!(cfg.alpha_hot, PersonalizationConfig::default().alpha_hot);
}
