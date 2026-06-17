use arag_cli::{bm25, chunker, tokenizer};
use criterion::{black_box, criterion_group, criterion_main, Criterion};

criterion_group!(
    benches,
    bm25_normalize_keywords,
    token_estimate_chinese,
    token_estimate_english,
    token_truncate,
    chunker_split_markdown
);

criterion_main!(benches);

fn bm25_normalize_keywords(c: &mut Criterion) {
    c.bench_function("bm25_normalize_keywords", |b| {
        b.iter(|| {
            let raw = vec![
                "  \"deep learning neural network\"  ".to_string(),
                "CNN".to_string(),
                "machine learning".to_string(),
            ];
            black_box(bm25::normalize_keywords(black_box(&raw)));
        });
    });
}

fn token_estimate_chinese(c: &mut Criterion) {
    let chinese_text = "This is a Chinese test text for benchmarking token estimation performance.
    Contains multiple lines and punctuation marks such as commas and periods.";

    c.bench_function("token_estimate_chinese", |b| {
        b.iter(|| {
            black_box(tokenizer::estimate_tokens(black_box(chinese_text)));
        });
    });
}

fn token_estimate_english(c: &mut Criterion) {
    let english_text = "This is an English text for benchmarking token estimation performance.
    Multiple lines with punctuation marks like commas and periods.";

    c.bench_function("token_estimate_english", |b| {
        b.iter(|| {
            black_box(tokenizer::estimate_tokens(black_box(english_text)));
        });
    });
}

fn token_truncate(c: &mut Criterion) {
    let text = "a".repeat(400);

    c.bench_function("token_truncate", |b| {
        b.iter(|| {
            black_box(tokenizer::truncate_to_tokens(black_box(&text), 50));
        });
    });
}

fn chunker_split_markdown(c: &mut Criterion) {
    let md_text = r#"# Character Introduction

## Klein

Klein Moretti is the protagonist of "Lord of the Mysteries". He is a transmigrator,
originally a chemist on Earth, who became a Beyonder after transmigrating to this world.

### Sequence Pathway

He chose the Fool pathway, a mysterious sequence path.

## Sequence 9: Beyonder

Beyonder is the starting point of his sequence, granting supernatural abilities.

## Skill List

1. Summon Angelwell
2. Fire Manipulation
3. Psychic Detection

### Code Example

```python
def hello():
    print("world")
```

## World Setting

This is a world full of mystery and danger.
"#;

    c.bench_function("chunker_split_markdown", |b| {
        b.iter(|| {
            black_box(chunker::split_text(
                black_box(md_text),
                black_box(800),
                black_box(100),
            ));
        });
    });
}
