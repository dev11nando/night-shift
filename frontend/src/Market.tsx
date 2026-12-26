import { useQuery } from "@tanstack/react-query";
import { api, type SalaryJob } from "./api";
import { LEVELS, money, safeUrl, salary } from "./format";

export function Market() {
  const query = useQuery({ queryKey: ["market"], queryFn: api.market });
  if (query.isPending) return <p className="notice">Carregando…</p>;
  if (query.isError) return <p className="notice bad">{query.error.message}</p>;
  const { buckets, jobs } = query.data;
  if (!jobs.length) return <p className="notice">Nenhuma vaga com salário publicado ainda.</p>;
  return (
    <main className="page">
      <h1>Mercado</h1>
      <p className="muted">
        Salário mensal publicado nas vagas coletadas. Poucas empresas publicam, então trate como amostra.
      </p>

      <h2>Mediana por nível e contrato</h2>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Nível</th>
              <th>Contrato</th>
              <th className="num">Vagas</th>
              <th className="num">Mínimo</th>
              <th className="num">Máximo</th>
            </tr>
          </thead>
          <tbody>
            {buckets.map((b) => (
              <tr key={`${b.level}-${b.contract}`}>
                <td>{level(b.level)}</td>
                <td>{b.contract?.toUpperCase() ?? "Não informado"}</td>
                <td className="num">{b.count}</td>
                <td className="num">{b.median_min === null ? "–" : money(b.median_min)}</td>
                <td className="num">{b.median_max === null ? "–" : money(b.median_max)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <h2>Vagas com salário ({jobs.length})</h2>
      <ul className="plain">
        {jobs.map((j) => (
          <Row key={j.id} job={j} />
        ))}
      </ul>
    </main>
  );
}

const level = (key: string | null) => (key ? (LEVELS[key] ?? key) : "Não informado");

function Row({ job }: { job: SalaryJob }) {
  const url = safeUrl(job.url);
  const facts = [job.company, job.level && level(job.level), job.contract?.toUpperCase()].filter(Boolean);
  return (
    <li>
      {url ? (
        <a href={url} target="_blank" rel="noopener">
          {job.title}
        </a>
      ) : (
        job.title
      )}
      <span className="muted">{facts.join(", ")}</span>
      <span className="pay">{salary(job)}</span>
    </li>
  );
}
