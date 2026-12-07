import React, { useEffect, useState } from "react";
import Head from "next/head";
import { useRouter } from "next/router";
import jsCookie from "js-cookie";
import {
  Box, Button, Card, CardContent, Chip, CircularProgress, FormControlLabel,
  Link, Stack, Switch, TextField, Tooltip, Typography,
} from "@mui/material";
import SearchIcon from "@mui/icons-material/Search";

import {
  BASE_URL_CLIENT, CONCEPT_SEARCH_ENDPOINT, CONCEPT_SIMILAR_ENDPOINT, CONCEPT_TAGS_ENDPOINT,
} from "../static/constants";

const FIELD_LABELS = { title: "title", hashtags: "hashtag", tags: "concept tag", description: "description" };

async function getJSON(endpoint, params) {
  const url = BASE_URL_CLIENT + endpoint + "?" + new URLSearchParams(params).toString();
  const res = await fetch(url, { headers: new Headers({ Authorization: jsCookie.get("token") }) });
  const data = await res.json();
  if (!res.ok) throw new Error(data.message || "Request failed");
  return data;
}

function ResultCard({ result, onTag, nested }) {
  const [similar, setSimilar] = useState(null);
  const [loadingSimilar, setLoadingSimilar] = useState(false);

  const toggleSimilar = async () => {
    if (similar) { setSimilar(null); return; }
    setLoadingSimilar(true);
    try {
      const data = await getJSON(CONCEPT_SIMILAR_ENDPOINT, { id: result.submission_id, k: 5 });
      setSimilar(data.results);
    } catch (e) {
      setSimilar([]);
    }
    setLoadingSimilar(false);
  };

  return (
    <Card variant="outlined" sx={{ mb: 1.5 }}>
      <CardContent sx={{ pb: "12px !important" }}>
        <Stack direction="row" justifyContent="space-between" alignItems="baseline" spacing={2}>
          <Typography variant={nested ? "subtitle2" : "subtitle1"} sx={{ fontWeight: 600 }}>
            {result.url ? <Link href={result.url} target="_blank" rel="noopener" underline="hover">{result.title}</Link> : result.title}
          </Typography>
          <Tooltip title="BM25F score">
            <Typography variant="caption" color="text.secondary">{result.score}</Typography>
          </Tooltip>
        </Stack>

        {!nested && result.snippet && (
          <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>{result.snippet}</Typography>
        )}

        {Object.keys(result.matched_fields || {}).length > 0 && (
          <Typography variant="caption" color="text.secondary" component="div" sx={{ mt: 0.5 }}>
            Matched in {Object.entries(result.matched_fields)
              .map(([field, terms]) => FIELD_LABELS[field] + " (" + terms.join(", ") + ")").join(" · ")}
          </Typography>
        )}

        {result.concept_tags.length > 0 && (
          <Stack direction="row" spacing={0.5} sx={{ mt: 1, flexWrap: "wrap", rowGap: 0.5 }}>
            {result.concept_tags.map((tag) => (
              <Chip key={tag} label={tag} size="small" color="primary" variant="outlined" onClick={() => onTag(tag)} />
            ))}
          </Stack>
        )}

        {!nested && result.related_resources.length > 0 && (
          <Box sx={{ mt: 1 }}>
            <Typography variant="caption" color="text.secondary">Related resources: </Typography>
            {result.related_resources.map((r, i) => (
              <Typography key={r.url} variant="caption" component="span">
                {i > 0 && " · "}
                <Link href={r.url} target="_blank" rel="noopener" underline="hover">{r.title || r.url}</Link>
              </Typography>
            ))}
          </Box>
        )}

        {!nested && (
          <Box sx={{ mt: 1 }}>
            <Button size="small" onClick={toggleSimilar} disabled={loadingSimilar}>
              {loadingSimilar ? "Finding…" : similar ? "Hide similar proposals" : "Similar proposals"}
            </Button>
            {similar && (
              <Box sx={{ pl: 2, mt: 1, borderLeft: "2px solid #e0e0e0" }}>
                {similar.length === 0 && <Typography variant="body2">No similar proposals found.</Typography>}
                {similar.map((s) => <ResultCard key={s.submission_id} result={s} onTag={onTag} nested />)}
              </Box>
            )}
          </Box>
        )}
      </CardContent>
    </Card>
  );
}

export default function ConceptMatch() {
  const [query, setQuery] = useState("");
  const [useRm3, setUseRm3] = useState(false);
  const [useConcepts, setUseConcepts] = useState(true);
  const [tag, setTag] = useState("");
  const [tags, setTags] = useState([]);
  const [total, setTotal] = useState(0);
  const [source, setSource] = useState("");
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const router = useRouter();
  // Arriving from the homepage box (/concept-match?query=...): run that search.
  useEffect(() => {
    if (!router.isReady) return;
    const q = typeof router.query.query === "string" ? router.query.query : "";
    if (q) {
      setQuery(q);
      runSearch(q);
    }
  }, [router.isReady]);

  useEffect(() => {
    getJSON(CONCEPT_TAGS_ENDPOINT, {})
      .then((d) => { setTags(d.tags.slice(0, 15)); setTotal(d.proposals); setSource(d.source || ""); })
      .catch((e) => setError(e.message));
  }, []);

  const runSearch = async (q = query, rm3 = useRm3, t = tag, concepts = useConcepts) => {
    if (!q.trim()) return;
    setLoading(true);
    setError("");
    try {
      const params = { query: q, k: 10, rm3: rm3 ? 1 : 0, concepts: concepts ? 1 : 0 };
      if (t) params.tag = t;
      setData(await getJSON(CONCEPT_SEARCH_ENDPOINT, params));
    } catch (e) {
      setError(e.message);
    }
    setLoading(false);
  };

  const pickTag = (t) => {
    const next = t === tag ? "" : t;
    setTag(next);
    runSearch(query, useRm3, next);
  };

  return (
    <Box sx={{ maxWidth: 900, mx: "auto", px: 2, pt: "96px", pb: 6 }}>
      <Head>
        <title>Concept Match - TextData</title>
        <link rel="icon" href="/images/tree32.png" />
      </Head>

      <Typography variant="h5" sx={{ fontWeight: 600 }}>Concept Match</Typography>
      <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
        Search {total ? total + " " : ""}CS410 proposals with field-weighted BM25 (title &gt; hashtags &gt; concept tags
        &gt; description), CS410 concept matching, and optional RM3 query expansion.
        {source === "database" ? " Live from TextData: new and edited proposals appear within a minute." : ""}
      </Typography>

      <Stack direction="row" spacing={1} alignItems="center">
        <TextField
          fullWidth size="small" placeholder="e.g. relevance feedback, topic model, resume matching"
          value={query} onChange={(e) => setQuery(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter") runSearch(); }}
        />
        <Button variant="contained" startIcon={<SearchIcon />} onClick={() => runSearch()} disabled={loading}>Search</Button>
      </Stack>

      <Stack direction="row" spacing={2} sx={{ mt: 1 }}>
        <FormControlLabel
          control={<Switch checked={useConcepts} onChange={(e) => { setUseConcepts(e.target.checked); runSearch(query, useRm3, tag, e.target.checked); }} />}
          label="Match CS410 concepts"
        />
        <FormControlLabel
          control={<Switch checked={useRm3} onChange={(e) => { setUseRm3(e.target.checked); runSearch(query, e.target.checked, tag); }} />}
          label="Expand query with RM3"
        />
      </Stack>

      {tags.length > 0 && (
        <Stack direction="row" spacing={0.5} sx={{ my: 1, flexWrap: "wrap", rowGap: 0.5 }}>
          <Typography variant="caption" color="text.secondary" sx={{ mr: 0.5, alignSelf: "center" }}>Filter by concept:</Typography>
          {tags.map((t) => (
            <Chip key={t.tag} size="small" label={t.tag + " (" + t.count + ")"}
              color={t.tag === tag ? "primary" : "default"} onClick={() => pickTag(t.tag)} />
          ))}
        </Stack>
      )}

      {error && <Typography color="error" sx={{ my: 2 }}>{error}</Typography>}
      {loading && <Box sx={{ my: 3, textAlign: "center" }}><CircularProgress size={28} /></Box>}

      {!loading && data && (
        <Box sx={{ mt: 2 }}>
          {data.concepts && data.concepts.length > 0 && (
            <Typography variant="body2" color="text.secondary" sx={{ mb: 0.5 }}>
              Concepts: {data.concepts.join(", ")}
            </Typography>
          )}
          {data.expansion_terms.length > 0 && (
            <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>
              RM3 added: {data.expansion_terms.map((e) => e.term).join(", ")}
            </Typography>
          )}
          <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>
            {data.results.length} result{data.results.length === 1 ? "" : "s"}{tag ? " tagged " + tag : ""}
          </Typography>
          {data.results.map((r) => <ResultCard key={r.submission_id} result={r} onTag={pickTag} />)}
        </Box>
      )}
    </Box>
  );
}

export async function getServerSideProps(context) {
  if (context.req.cookies.token === "" || context.req.cookies.token === undefined) {
    return { redirect: { destination: "/auth", permanent: false } };
  }
  return { props: {} };
}
