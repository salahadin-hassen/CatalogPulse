import { Link, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { Layout } from "./components/Layout";
import { Empty, PageHeader } from "./components/ui";
import { ChangesPage } from "./pages/Changes";
import { LandingPage } from "./pages/Landing";
import { OverviewPage } from "./pages/Overview";
import { ProductDetailPage, ProductsPage } from "./pages/Products";
import { QualityPage } from "./pages/Quality";
import { RunDetailPage, RunsPage } from "./pages/Runs";
import { SourcesPage } from "./pages/Sources";

/** Dashboard URLs used to live at the root; keep old links working. */
function ToApp() {
  const { pathname, search } = useLocation();
  return <Navigate to={`/app${pathname}${search}`} replace />;
}

const LEGACY = ["sources", "runs", "runs/:id", "products", "products/:id", "changes", "quality"];

export function AppRoutes() {
  return (
    <Routes>
      <Route index element={<LandingPage />} />
      {LEGACY.map((path) => (
        <Route key={path} path={path} element={<ToApp />} />
      ))}
      <Route path="app" element={<Layout />}>
        <Route index element={<OverviewPage />} />
        <Route path="sources" element={<SourcesPage />} />
        <Route path="runs" element={<RunsPage />} />
        <Route path="runs/:id" element={<RunDetailPage />} />
        <Route path="products" element={<ProductsPage />} />
        <Route path="products/:id" element={<ProductDetailPage />} />
        <Route path="changes" element={<ChangesPage />} />
        <Route path="quality" element={<QualityPage />} />
        <Route path="*" element={<NotFound />} />
      </Route>
      <Route path="*" element={<Layout />}>
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  );
}

function NotFound() {
  return (
    <>
      <PageHeader title="Page not found" />
      <Empty title="There's nothing at this address">
        <Link className="text-accent hover:underline" to="/app">
          Go to the dashboard
        </Link>{" "}
        or{" "}
        <Link className="text-accent hover:underline" to="/">
          the product site
        </Link>
        .
      </Empty>
    </>
  );
}
