import { useCallback, useEffect, useState } from "react";
import { normalizeApiError, type ApiErrorInfo } from "../api/client";

export interface QueryState<T> {
  data: T | null;
  loading: boolean;
  error: ApiErrorInfo | null;
  lastUpdatedUtc: string | null;
  refetch: () => void;
}

export function useApiQuery<T>(
  fetcher: (signal: AbortSignal) => Promise<T>,
  deps: readonly unknown[] = []
): QueryState<T> {
  const [data, setData] = useState<T | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<ApiErrorInfo | null>(null);
  const [lastUpdatedUtc, setLastUpdatedUtc] = useState<string | null>(null);
  const [nonce, setNonce] = useState(0);

  const refetch = useCallback(() => {
    setNonce((n) => n + 1);
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    setLoading(true);
    setError(null);

    fetcher(controller.signal)
      .then((result) => {
        if (!active) return;
        setData(result);
        setLastUpdatedUtc(new Date().toISOString());
        setLoading(false);
      })
      .catch((err) => {
        if (!active || controller.signal.aborted) return;
        setError(normalizeApiError(err));
        setLoading(false);
      });

    return () => {
      active = false;
      controller.abort();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, nonce]);

  return { data, loading, error, lastUpdatedUtc, refetch };
}
