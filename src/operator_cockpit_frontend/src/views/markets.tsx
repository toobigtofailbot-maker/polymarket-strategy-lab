import { useQuery } from "@tanstack/react-query";
import { marketCountsQuery, marketRecentQuery } from "../api";
import { ObservationChart } from "../charts";
import { AskHermes, DataTable, isEmptyList, Panel, QueryState, StatusPill, Token, utc, Value, word, yesNo } from "../ui";

export function MarketView() {
  const recent = useQuery(marketRecentQuery);
  const counts = useQuery(marketCountsQuery);
  return (
    <>
      <QueryState query={recent} label="market observations" isEmpty={isEmptyList}>
        {(data) => (
          <Panel title="Recent market observations">
            <p className="source-line">
              Source: market-truth store, the newest {data.count} of at most {data.limit} records. Last receipt:{" "}
              {utc(data.items[0].received_at) ?? data.items[0].received_at}.
            </p>
            <DataTable label="Recent market observations" headers={["Received", "Source", "Event", "Market / Asset", "Status", "Book ready"]}>
              {data.items.map((item, index) => (
                <tr key={item.observation_id + index}>
                  <td className="num">{utc(item.received_at) ?? item.received_at}</td>
                  <td>{item.source_kind}</td>
                  <td>{item.event_kind}</td>
                  <td>
                    <Value shown={word(item.market_id, "no market named")} />
                    <br />
                    <Token>{item.asset_id || "no asset named"}</Token>
                    {item.market_id !== null && (
                      <>
                        <br />
                        <AskHermes view="market" id={item.market_id}>
                          Ask Hermes about this market
                        </AskHermes>
                      </>
                    )}
                  </td>
                  <td>
                    <StatusPill tone={item.status === "ACCEPTED" ? "success" : "warning"}>{item.status}</StatusPill>
                  </td>
                  <td>{yesNo(item.book_ready)}</td>
                </tr>
              ))}
            </DataTable>
          </Panel>
        )}
      </QueryState>
      <QueryState query={counts} label="observation counts">
        {(data) => <ObservationChart marketTruth={data.market_truth} />}
      </QueryState>
      <Panel title="What has no source here">
        <p>
          This Control Center reads recorded observations only. Prices over time, the depth of an order book, traded volume and the
          names of the markets have no source here, so this page shows none of them.
        </p>
      </Panel>
    </>
  );
}
