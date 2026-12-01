import { useEffect } from "react";
import { Link, NavLink, Route, Routes, useLocation } from "react-router-dom";
import Forecast from "./pages/Forecast";
import Home from "./pages/Home";
import NotFound from "./pages/NotFound";
import Purchase from "./pages/Purchase";
import PurchaseStore from "./pages/PurchaseStore";
import Store from "./pages/Store";

export default function App() {
  const { pathname } = useLocation();
  useEffect(() => {
    window.scrollTo(0, 0);
  }, [pathname]);
  return (
    <>
      <header className="topbar">
        <div className="topbar-inner">
          <Link to="/" className="brand"><img src="/favicon.svg" alt="" /><span>eovictor demos</span></Link>
          <nav className="nav">
            <NavLink to="/forecast">Forecast</NavLink>
            <NavLink to="/recommendations">Purchasing</NavLink>
            <a href="https://eovictor.com">eovictor.com</a>
          </nav>
        </div>
      </header>
      <main>
        <Routes>
          <Route path="/" element={<Home />} />
          <Route path="/forecast" element={<Forecast />} />
          <Route path="/forecast/store/:id" element={<Store />} />
          <Route path="/recommendations" element={<Purchase />} />
          <Route path="/recommendations/store/:id" element={<PurchaseStore />} />
          <Route path="*" element={<NotFound />} />
        </Routes>
      </main>
      <footer>
        <div className="page">
          <span>All data is synthetic: a simulated Brazilian retail franchise network.</span>
          <a href="https://github.com/victorac/eovictor-demos">Source on GitHub</a>
        </div>
      </footer>
    </>
  );
}
