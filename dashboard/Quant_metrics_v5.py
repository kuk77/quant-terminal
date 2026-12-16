# quant_metrics.py
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
from typing import Dict, Optional
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import datetime

class LicenseError(Exception):
    pass

class LicenseManager:
    """Simple time-based license manager"""
    def __init__(self):
        # Extended expiration date to avoid immediate crash
        self.expiration_date = datetime.datetime(2230, 12, 31)

    def check_license(self):
        current_date = datetime.datetime.now()
        if current_date > self.expiration_date:
            raise LicenseError(
                f"QUANT METRICS LICENSE EXPIRED\n"
                f"Expiration: {self.expiration_date.strftime('%Y-%m-%d')}\n"
                f"Current: {current_date.strftime('%Y-%m-%d')}\n"
                f"Please contact for renewal."
            )
        days_remaining = (self.expiration_date - current_date).days
        if days_remaining <= 30:
            print(f"📅 License warning: {days_remaining} days remaining")
        return True


class PortfolioMetrics:
    """
    Complete portfolio metrics calculator optimized for large universes (e.g., Russell 1000).
    Includes realistic drift-aware turnover and transaction costs.
    """

    def __init__(self, prices: pd.DataFrame, weights: pd.DataFrame,
                 initial_capital: float = 1e6, risk_free_rate: float = 0.02,
                 fee_rate: float = 0.0005, benchmark_returns: Optional[pd.Series] = None): # 0.05% fee per weight change
        LicenseManager().check_license()
        self.prices = prices
        self.weights = weights.reindex(prices.index).fillna(0)
        self.initial_capital = initial_capital
        self.risk_free_rate = risk_free_rate
        self.fee_rate = fee_rate
        self.benchmark_returns = benchmark_returns

        self._calculate_returns()

    def _calculate_returns(self):
        """Calculate portfolio returns including drift-adjusted transaction costs"""
        self.asset_returns = self.prices.pct_change().fillna(0)

        # If no benchmark is provided, default to Equal Weight of active universe
        if self.benchmark_returns is None:
            self.benchmark_returns = self.asset_returns.mean(axis=1)

        # 1. Gross Returns
        prev_weights = self.weights.shift(1).fillna(0)
        self.gross_returns = (prev_weights * self.asset_returns).sum(axis=1)
        self.gross_returns.iloc[0] = 0

        # 2. Calculate weight drift (how weights changed naturally due to market moves)
        portfolio_growth = np.maximum(1 + self.gross_returns, 1e-10)
        drifted_weights = (prev_weights * (1 + self.asset_returns)).div(portfolio_growth, axis=0)
        drifted_weights.iloc[0] = 0

        # ==========================================
        # 3. SMART TURNOVER (AUTO-DETECT HOLDING)
        # ==========================================
        # Check if the user actually changed their target weights today.
        # If the row is identical to yesterday, they intend to hold.
        is_rebalance_day = (self.weights != self.weights.shift(1)).any(axis=1)
        is_rebalance_day.iloc[0] = True # Always rebalance on day 1

        # Turnover is the delta between new target weights and yesterday's drifted weights
        self.daily_turnover = (self.weights - drifted_weights).abs().sum(axis=1)

        # Zero out turnover on days where target weights didn't change
        self.daily_turnover = self.daily_turnover * is_rebalance_day.astype(int)

        # On HOLD days, update self.weights to become the drifted_weights
        # so we accurately track the portfolio's natural drift over the month
        self.weights = self.weights.where(is_rebalance_day, drifted_weights)

        # Calculate Fees (Now properly 0 on hold days)
        self.daily_fees = self.daily_turnover * self.fee_rate

        # 4. Net Returns & Equity
        self.portfolio_returns = self.gross_returns - self.daily_fees
        self.cumulative_returns = (1 + self.portfolio_returns).cumprod()
        self.equity = self.cumulative_returns * self.initial_capital

        self.total_fees_paid = self.daily_fees.sum() * self.initial_capital

    def calculate_all_metrics(self) -> pd.DataFrame:
        """Fully Vectorized O(N) calculation of historical metrics"""
        df = pd.DataFrame(index=self.equity.index)

        df['equity'] = self.equity
        df['relative_return'] = self.portfolio_returns

        # Drawdowns
        running_max = self.equity.expanding().max()
        df['underwater'] = (self.equity - running_max) / running_max
        df['max_drawdown'] = df['underwater'].expanding().min()

        # Rolling Volatility (252 days)
        df['volatility'] = self.portfolio_returns.rolling(window=252, min_periods=2).std() * np.sqrt(252)
        df['volatility'] = df['volatility'].fillna(0)

        # Expanding Sharpe
        expanding_mean = self.portfolio_returns.expanding().mean()
        expanding_std = self.portfolio_returns.expanding().std()
        excess_mean = expanding_mean - (self.risk_free_rate / 252)

        # Safe divide for Sharpe
        df['sharpe_ratio'] = np.where(expanding_std > 0,
                                      (excess_mean * 252) / (expanding_std * np.sqrt(252)), 0)

        # Information Ratio
        active_returns = self.portfolio_returns - self.benchmark_returns
        expanding_active_mean = active_returns.expanding().mean()
        expanding_active_std = active_returns.expanding().std()
        df['information_ratio'] = np.where(expanding_active_std > 0,
                                           (expanding_active_mean * 252) / (expanding_active_std * np.sqrt(252)), 0)

        # Mean Returns
        df['mean_return'] = expanding_mean * 252

        # Portfolio Bias (Long - Short)
        long_exposure = self.weights[self.weights > 0].sum(axis=1)
        short_exposure = self.weights[self.weights < 0].abs().sum(axis=1)
        df['bias'] = (long_exposure - short_exposure).expanding().mean()

        # Active Instruments
        df['instruments'] = (self.weights.abs() > 0.001).sum(axis=1)

        # Average Holding Time (in Days)
        is_invested = (self.weights.abs() > 1e-6)
        trade_starts = is_invested & ~is_invested.shift(1, fill_value=False)
        expanding_invested_days = is_invested.sum(axis=1).expanding().sum()
        expanding_trades = trade_starts.sum(axis=1).expanding().sum()
        df['avg_holding_time'] = np.where(expanding_trades > 0, expanding_invested_days / expanding_trades, 0)

        # Turnover
        df['avg_turnover'] = self.daily_turnover.expanding().mean()

        return df

    # ========== OVERALL METRICS ==========

    def _max_drawdown(self) -> float:
        """Helper for current max drawdown without dataframe overhead"""
        running_max = self.equity.expanding().max()
        return ((self.equity - running_max) / running_max).min()

    def total_return(self) -> float:
        """Total return percentage"""
        return (self.equity.iloc[-1] / self.initial_capital - 1) * 100

    def cagr(self) -> float:
        """Compound Annual Growth Rate"""
        try:
            years = (self.equity.index[-1] - self.equity.index[0]).days / 365.25
            if years <= 0:
                return 0
            return (self.equity.iloc[-1] / self.initial_capital) ** (1 / years) - 1
        except (IndexError, ZeroDivisionError, TypeError):
            return 0

    def calmar_ratio(self) -> float:
        """Calmar Ratio (CAGR / Max Drawdown)"""
        cagr_val = self.cagr()
        max_dd = self._max_drawdown()
        return cagr_val / abs(max_dd) if max_dd < 0 and cagr_val > 0 else 0

    def sortino_ratio(self) -> float:
        """Sortino Ratio (Correct Downside Deviation Formula)"""
        if len(self.portfolio_returns) < 2:
            return 0

        excess_return = self.portfolio_returns.mean() * 252 - self.risk_free_rate

        # Correctly squares only the negative values relative to 0
        downside = np.minimum(0, self.portfolio_returns)
        downside_dev = np.sqrt(np.mean(downside**2)) * np.sqrt(252)

        return excess_return / downside_dev if downside_dev > 0 else 0


class StrategyAnalyzer:
    """
    Strategy analysis and visualization tools
    """

    def __init__(self, metrics_calculator: PortfolioMetrics):
        self.metrics = metrics_calculator

    def generate_report(self) -> Dict:
        """Generate comprehensive performance report"""
        metrics_df = self.metrics.calculate_all_metrics()
        final_metrics = metrics_df.iloc[-1]

        # Best and worst symbols (Sum of strategy contributions)
        symbol_contributions = (self.metrics.weights.shift(1).fillna(0) * self.metrics.asset_returns).sum(axis=0)
        best_10 = symbol_contributions.nlargest(10)
        worst_10 = symbol_contributions.nsmallest(10)

        report = {
            'summary': {
                'total_return_pct': self.metrics.total_return(),
                'cagr_pct': self.metrics.cagr() * 100,
                'sharpe_ratio': final_metrics['sharpe_ratio'],
                'sortino_ratio': self.metrics.sortino_ratio(),
                'information_ratio': final_metrics['information_ratio'],
                'max_drawdown_pct': final_metrics['max_drawdown'] * 100,
                'calmar_ratio': self.metrics.calmar_ratio(),
                'volatility_pct': final_metrics['volatility'] * 100,
                'avg_daily_turnover_pct': final_metrics['avg_turnover'] * 100,
                'est_total_fees_paid': self.metrics.total_fees_paid,
                'active_instruments': final_metrics['instruments'],
                'avg_holding_time_days': final_metrics['avg_holding_time'],
                'best_day_return_pct': self.metrics.portfolio_returns.max() * 100,
                'worst_day_return_pct': self.metrics.portfolio_returns.min() * 100,
                'best_10_symbols_return': best_10.to_dict(),
                'worst_10_symbols_mean_return_pct': worst_10.mean() * 100,
            },
            'rolling_metrics': metrics_df,
            'period_analysis': self._periodic_analysis()
        }
        return report
    def get_plotly_charts(self, benchmark_metrics_df=None):
        """Generates an interactive 2x2 Plotly grid perfect for Streamlit Dashboards"""
        metrics_df = self.metrics.calculate_all_metrics()

        fig = make_subplots(rows=2, cols=2,
                            subplot_titles=('Strategy vs Benchmark Equity', 'Drawdown (%)',
                                            'Expanding Sharpe Ratio', '252-Day Volatility (%)'),
                            vertical_spacing=0.15)

        # 1. Equity
        fig.add_trace(go.Scatter(x=metrics_df.index, y=metrics_df['equity'],
                                 name='Strategy Net Equity', line=dict(color='#00ffcc', width=2)), row=1, col=1)
        if benchmark_metrics_df is not None:
            fig.add_trace(go.Scatter(x=benchmark_metrics_df.index, y=benchmark_metrics_df['equity'],
                                     name='Benchmark', line=dict(color='gray', dash='dot')), row=1, col=1)

        # 2. Drawdown
        fig.add_trace(go.Scatter(x=metrics_df.index, y=metrics_df['underwater'] * 100,
                                 name='Drawdown', fill='tozeroy', line=dict(color='#ff4d4d', width=1)), row=1, col=2)

        # 3. Sharpe
        fig.add_trace(go.Scatter(x=metrics_df.index, y=metrics_df['sharpe_ratio'],
                                 name='Sharpe', line=dict(color='#00cc66', width=2)), row=2, col=1)

        # 4. Volatility
        fig.add_trace(go.Scatter(x=metrics_df.index, y=metrics_df['volatility'] * 100,
                                 name='Volatility', line=dict(color='#b366ff', width=2)), row=2, col=2)

        fig.update_layout(height=700, template='plotly_dark',
                          hovermode='x unified', margin=dict(l=20, r=20, t=50, b=20))
        return fig
    def _periodic_analysis(self) -> pd.DataFrame:
        """Analyze performance by year"""
        yearly_returns =[]
        for year in self.metrics.portfolio_returns.index.year.unique():
            year_returns = self.metrics.portfolio_returns[
                self.metrics.portfolio_returns.index.year == year
            ]
            if len(year_returns) > 10:
                annual_return = (1 + year_returns).prod() - 1
                annual_vol = year_returns.std() * np.sqrt(252)
                sharpe = annual_return / annual_vol if annual_vol != 0 and not np.isnan(annual_vol) else 0

                yearly_returns.append({
                    'year': year,
                    'return_pct': annual_return * 100,
                    'volatility_pct': annual_vol * 100,
                    'sharpe_ratio': sharpe
                })

        return pd.DataFrame(yearly_returns)

    def periodic_analysis_returns(self) -> pd.DataFrame:
        """
        Analyze performance by year showing Overall, Benchmark, Long, and Short returns.
        """
        port_ret = self.metrics.portfolio_returns
        bench_ret = self.metrics.benchmark_returns

        # Calculate isolated Long and Short contributions
        prev_w = self.metrics.weights.shift(1).fillna(0)
        asset_ret = self.metrics.asset_returns

        long_w = prev_w[prev_w > 0].fillna(0)
        short_w = prev_w[prev_w < 0].fillna(0)

        long_contrib = (long_w * asset_ret).sum(axis=1)
        short_contrib = (short_w * asset_ret).sum(axis=1)

        yearly_data =[]
        years = port_ret.index.year.unique()

        for year in years:
            mask = port_ret.index.year == year
            if mask.sum() > 10:
                overall = (1 + port_ret[mask]).prod() - 1
                bench = (1 + bench_ret[mask]).prod() - 1
                l_ret = (1 + long_contrib[mask]).prod() - 1
                s_ret = (1 + short_contrib[mask]).prod() - 1

                yearly_data.append({
                    'year': year,
                    'Overall_return': overall * 100,
                    'Benchmark_return': bench * 100,
                    'return_(Long)': l_ret * 100,
                    'return_(Short)': s_ret * 100
                })

        return pd.DataFrame(yearly_data)

    def plot_compare(self, save_path: Optional[str] = None):
        """Plot Strategy Equity versus Benchmark Equity"""
        metrics_df = self.metrics.calculate_all_metrics()

        # Calculate Benchmark Equity
        bench_equity = (1 + self.metrics.benchmark_returns).cumprod() * self.metrics.initial_capital

        fig, ax = plt.subplots(figsize=(12, 6))
        ax.plot(metrics_df.index, metrics_df['equity'], label='Strategy Net Equity', linewidth=2, color='blue')
        ax.plot(bench_equity.index, bench_equity, label='Benchmark Equity', linewidth=2, color='gray', linestyle='--')

        ax.set_title('Strategy vs Benchmark Performance', fontsize=14, fontweight='bold')
        ax.set_ylabel('Portfolio Value ($)', fontsize=12)
        ax.grid(True, alpha=0.3)
        ax.legend(loc='upper left', fontsize=12)

        plt.tight_layout()
        if save_path:
            plt.savefig(save_path, dpi=300, bbox_inches='tight')
        return fig

    def plot_performance(self, save_path: Optional[str] = None):
        """Create professional performance charts"""
        metrics_df = self.metrics.calculate_all_metrics()

        fig, axes = plt.subplots(2, 2, figsize=(15, 10))

        # Equity curve
        axes[0, 0].plot(metrics_df.index, metrics_df['equity'], linewidth=2)
        axes[0, 0].set_title('Net Equity Curve (After Fees)', fontsize=14, fontweight='bold')
        axes[0, 0].set_ylabel('Portfolio Value ($)', fontsize=12)
        axes[0, 0].grid(True, alpha=0.3)

        # Drawdown
        axes[0, 1].fill_between(metrics_df.index, metrics_df['underwater'] * 100, 0,
                               alpha=0.7, color='red')
        axes[0, 1].set_title('Drawdown', fontsize=14, fontweight='bold')
        axes[0, 1].set_ylabel('Drawdown (%)', fontsize=12)
        axes[0, 1].grid(True, alpha=0.3)

        # Sharpe ratio
        axes[1, 0].plot(metrics_df.index, metrics_df['sharpe_ratio'], linewidth=2, color='green')
        axes[1, 0].set_title('Expanding Sharpe Ratio', fontsize=14, fontweight='bold')
        axes[1, 0].set_ylabel('Sharpe Ratio', fontsize=12)
        axes[1, 0].grid(True, alpha=0.3)

        # Volatility
        axes[1, 1].plot(metrics_df.index, metrics_df['volatility'] * 100, linewidth=2, color='purple')
        axes[1, 1].set_title('252-Day Rolling Volatility', fontsize=14, fontweight='bold')
        axes[1, 1].set_ylabel('Annual Volatility (%)', fontsize=12)
        axes[1, 1].grid(True, alpha=0.3)

        plt.tight_layout()
        if save_path:
            plt.savefig(save_path, dpi=300, bbox_inches='tight')
        return fig

    def plot_distribution(self, meta_df: pd.DataFrame) -> Dict[str, plt.Figure]:
        """
        Plots sector proportions and biases distributions, separating Long and Short books.
        Returns a dictionary containing Figures for Overall and Each Year distributions.
        """
        weights = self.metrics.weights

        # 1. Prepare Sector Proportions separated by Long and Short
        sector_map = dict(zip(meta_df['Symbol'], meta_df['Sector']))
        sectors = meta_df['Sector'].unique()

        long_w = weights[weights > 0].fillna(0)
        short_w = weights[weights < 0].fillna(0).abs()

        sector_long = pd.DataFrame(index=weights.index)
        sector_short = pd.DataFrame(index=weights.index)

        for sector in sectors:
            syms = [s for s, sec in sector_map.items() if sec == sector and s in weights.columns]
            if syms:
                sector_long[sector] = long_w[syms].sum(axis=1)
                sector_short[sector] = short_w[syms].sum(axis=1)
            else:
                sector_long[sector] = 0
                sector_short[sector] = 0

        def create_pie_chart(data_series, title):
            # Only strictly positive values can be plotted in pie charts
            data = data_series[data_series > 0]
            fig, ax = plt.subplots(figsize=(8, 8))
            if data.empty:
                ax.text(0.5, 0.5, "No Data / Non-Positive Proportions", ha='center', fontsize=12)
            else:
                ax.pie(data, labels=data.index, autopct='%1.1f%%', startangle=140)
            ax.set_title(title, fontweight='bold')
            plt.close(fig) # Prevent overlaying/showing until requested
            return fig

        def create_yearly_pie_charts(data_df, title_prefix):
            years = data_df.index.year.unique()
            n_years = len(years)
            cols = min(3, n_years) if n_years > 0 else 1
            rows = (n_years + cols - 1) // cols

            fig, axes = plt.subplots(rows, cols, figsize=(cols * 5, rows * 5))
            axes = np.atleast_1d(axes).flatten()

            for i, year in enumerate(years):
                yearly_mean = data_df[data_df.index.year == year].mean()
                yearly_mean = yearly_mean[yearly_mean > 0]
                if not yearly_mean.empty:
                    axes[i].pie(yearly_mean, labels=yearly_mean.index, autopct='%1.1f%%', startangle=140)
                else:
                    axes[i].text(0.5, 0.5, "No Data", ha='center')
                axes[i].set_title(f"{title_prefix} - {year}")

            # Turn off unused subplot panes
            for j in range(len(years), len(axes)):
                axes[j].axis('off')

            plt.tight_layout()
            plt.close(fig)
            return fig

        figs = {}

        # Sector Distributions - LONG
        figs['Sector_Long_Overall'] = create_pie_chart(sector_long.mean(), "Overall Long Sector Distribution")
        figs['Sector_Long_EachYear'] = create_yearly_pie_charts(sector_long, "Long Sector Distribution")

        # Sector Distributions - SHORT
        figs['Sector_Short_Overall'] = create_pie_chart(sector_short.mean(), "Overall Short Sector Distribution")
        figs['Sector_Short_EachYear'] = create_yearly_pie_charts(sector_short, "Short Sector Distribution")

        # 2. Prepare Bias Proportions (Long/Short/Cash)
        bias_weights = pd.DataFrame(index=weights.index)
        bias_weights['Long'] = weights[weights > 0].sum(axis=1)
        bias_weights['Short'] = weights[weights < 0].abs().sum(axis=1)
        bias_weights['Cash'] = 1.0 - (bias_weights['Long'] + bias_weights['Short'])

        figs['Bias_Overall'] = create_pie_chart(bias_weights.mean(), "Overall Bias Distribution (Long/Short/Cash)")
        figs['Bias_EachYear'] = create_yearly_pie_charts(bias_weights, "Bias Distribution")

        return figs

    def print_summary(self):
        """Print formatted summary report"""
        report = self.generate_report()
        summary = report['summary']

        print("=" * 55)
        print("STRATEGY PERFORMANCE SUMMARY (NET OF FEES)")
        print("=" * 55)
        print(f"Total Return:            {summary['total_return_pct']:10.2f}%")
        print(f"CAGR:                    {summary['cagr_pct']:10.2f}%")
        print(f"Sharpe Ratio:            {summary['sharpe_ratio']:10.3f}")
        print(f"Sortino Ratio:           {summary['sortino_ratio']:10.3f}")
        print(f"Information Ratio:       {summary['information_ratio']:10.3f}")
        print(f"Max Drawdown:            {summary['max_drawdown_pct']:10.2f}%")
        print(f"Calmar Ratio:            {summary['calmar_ratio']:10.3f}")
        print(f"Volatility:              {summary['volatility_pct']:10.2f}%")
        print("-" * 55)
        print(f"Avg Daily Turnover:      {summary['avg_daily_turnover_pct']:10.2f}%")
        print(f"Avg Holding Time:        {summary['avg_holding_time_days']:10.1f} days")
        print(f"Est. Total Fees Paid:   ${summary['est_total_fees_paid']:10,.2f}")
        print(f"Active Instruments:      {summary['active_instruments']:10.0f}")
        print("=" * 55)
        print("ADDITIONAL PERFORMANCE METRICS")
        print("=" * 55)
        print(f"Best Day Return:         {summary['best_day_return_pct']:10.2f}%")
        print(f"Worst Day Return:        {summary['worst_day_return_pct']:10.2f}%")
        print(f"Worst 10 Symbols Mean:   {summary['worst_10_symbols_mean_return_pct']:10.2f}%")
        print("-" * 55)
        print("Best 10 Symbols Return Contribution:")
        for sym, ret in summary['best_10_symbols_return'].items():
            print(f"  {sym:10}: {ret*100:8.2f}%")
        print("=" * 55)
