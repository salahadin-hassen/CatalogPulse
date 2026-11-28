import { Link, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { Empty, PageHeader } from "./components/ui";
import { ChangesPage } from "./pages/Changes";
import { OverviewPage } from "./pages/Overview";
import { ProductDetailPage, ProductsPage } from "./pages/Products";
import { QualityPage } from "./pages/Quality";
import { RunDetailPage, RunsPage } from "./pages/Runs";
import { SourcesPage } from "./pages/Sources";

export function AppRoutes() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<OverviewPage />} />
        <Route path="sources" element={<SourcesPage />} />
        <Route path="runs" element={<RunsPage />} />
        <Route path="runs/:id" element={<RunDetailPage />} />
        <Route path="products" element={<ProductsPage />} />
        <Route path="products/:id" element={<ProductDetailPage />} />
        <Route path="changes" element={<ChangesPage />} />
        <Route path="quality" element={<QualityPage />} />
        <Route
          path="*"
          element={
            <>
              <PageHeader title="Page not found" />
              <Empty title="There's nothing at this address">
                <Link className="text-cyan hover:underline" to="/">
                  Back to the overview
                </Link>
              </Empty>
            </>
          }
        />
      </Route>
    </Routes>
  );
}
