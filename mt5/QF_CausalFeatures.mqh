//+------------------------------------------------------------------+
//| QF_CausalFeatures.mqh                                            |
//| Porte causal MQL5 das features originais QuantumFlow MT5         |
//| (Chat 7749142085). Somente leitura: nenhuma funcao de ordem.     |
//|                                                                  |
//| Espelha, sem retreinar nem alterar pesos/cortes:                 |
//|  - scripts/qf_mt5_data_profile.py  build_bins (perfil v2)        |
//|  - scripts/profit_rf_confidence.py base/history/examples         |
//|  - scripts/qf_mt5_observable_features.py build_observable_bins   |
//|    + _features (21)                                              |
//| Bins 10s [09:15,14:00) segundo de sessao declarado pelo chamador |
//| (epoch bruto + shift inteiro rotulado; nenhum shift assumido).   |
//| Features do bin k leem SOMENTE bins <= k; decisao em k+11;       |
//| alvo VWAP segundos k+11 -> k+21 (avaliacao, nao feature).       |
//| Tolerancias de paridade vs Python: contagens/volumes exatos;     |
//| features abs <= 1e-12 ou rel <= 1e-12; p abs <= 1e-12.          |
//+------------------------------------------------------------------+
#property strict

#define QF_START_SEC   33300          // 09:15:00
#define QF_END_SEC     50400          // 14:00:00 (exclusivo)
#define QF_NBINS       1710           // (END-START)/10
#define QF_NSEC        17100
#define QF_FLAG_BID    2
#define QF_FLAG_ASK    4
#define QF_FLAG_LAST   8
#define QF_FLAG_VOLUME 16
#define QF_FLAG_BUY    32
#define QF_FLAG_SELL   64
#define QF_KNOWN_MASK  0x7E
#define QF_FEATURE_TOL 1e-12
#define QF_PROB_TOL    1e-12

enum ENUM_QF_ROLE { QF_MINI = 0, QF_FULL = 1 };
enum ENUM_QF_ARM  { QF_ARM_MINI_ORIGINAL = 0, QF_ARM_PAIRED_ORIGINAL = 1,
                    QF_ARM_MINI_EXTENDED = 2, QF_ARM_PAIRED_EXTENDED = 3 };
// Motivos de abstencao (nunca fabricar feature/candidato):
enum ENUM_QF_ABSTAIN {
   QF_OK = 0,
   QF_ABSTAIN_BIN_NOT_CLOSED,     // watermark < k+10
   QF_ABSTAIN_NO_MINI_BIN,        // sem bin mini (com lado / observavel)
   QF_ABSTAIN_NOT_CANDIDATE,      // |buy-sell|*5 < buy+sell
   QF_ABSTAIN_MISSING_FULL,       // braco pareado sem bin cheio em k
   QF_ABSTAIN_END_OF_WINDOW,      // k+21 >= END
   QF_ABSTAIN_MISSING_ENDPOINT,   // avaliacao: sem VWAP k+11 ou k+21
   QF_ABSTAIN_BAD_K               // k fora da grade/janela
};

struct QFQuality {
   long rows;
   long rows_unknown_flags;
   long structural_rejected;
   long crossed_price_rejected;
   long invalid_time;
   long other_session_date;
   long outside_window;
   long quotes;
   long ambiguous_or_noside;
   long invalid_trade_price_or_qty;
   long sided_trades_in_bins;
   long observable_trades_in_bins;
   long spread_invalid_or_absent;
};

class QFCausalFeatures {
private:
   // Bins com lado [role][bin][buy,sell,large_buy,large_sell]
   long   m_sided[2][QF_NBINS][4];  // contagens/volumes inteiros
   bool   m_sided_present[2][QF_NBINS];
   // Bins observaveis (sem agressor) por role
   double m_obs_pv[2][QF_NBINS];
   long   m_obs_volume[2][QF_NBINS];
   long   m_obs_count[2][QF_NBINS];
   long   m_obs_large[2][QF_NBINS];
   double m_obs_high[2][QF_NBINS];
   double m_obs_low[2][QF_NBINS];
   double m_obs_last[2][QF_NBINS];
   double m_obs_spread_sum[2][QF_NBINS];
   long   m_obs_spread_n[2][QF_NBINS];
   bool   m_obs_present[2][QF_NBINS];
   // Precos por segundo do mini: com lado (QF008) e observavel
   double m_price_sided_pv[QF_NSEC];
   long   m_price_sided_vol[QF_NSEC];
   double m_price_obs_pv[QF_NSEC];
   long   m_price_obs_vol[QF_NSEC];
   long   m_watermark_sec;        // maior segundo de sessao ingerido (-1)
   QFQuality m_q[2];

   int BinIndex(const int k) const {
      if(k < QF_START_SEC || k >= QF_END_SEC || (k % 10) != 0) return -1;
      return (k - QF_START_SEC) / 10;
   }
   double ObsVwap(const int role, const int idx) const {
      if(idx < 0 || !m_obs_present[role][idx] || m_obs_volume[role][idx] <= 0)
         return 0.0;
      return m_obs_pv[role][idx] / (double)m_obs_volume[role][idx];
   }
   double Ret(const int role, const int k, const int back) const {
      int a = BinIndex(k), b = BinIndex(k - back);
      double va = ObsVwap(role, a), vb = ObsVwap(role, b);
      if(va <= 0.0 || vb <= 0.0) return 0.0;   // ausente -> 0 (Python _ret)
      return MathLog(va / vb);
   }
   // base() original: 3 features
   void Base(const int role, const int idx, const int side, double &out[],
             const int off) const {
      long buy = m_sided[role][idx][0], sell = m_sided[role][idx][1];
      long total = buy + sell;
      out[off + 0] = side * (double)(buy - sell) / (double)total;
      out[off + 1] = MathLog(1.0 + (double)total);
      out[off + 2] = side * (double)(m_sided[role][idx][2] - m_sided[role][idx][3]) / (double)total;
   }
   // history() original: 10 features, mascaras explicitas, sem futuro
   void History(const int role, const int k, const int side, double &out[],
                const int off) const {
      int idx = BinIndex(k);
      long current = m_sided[role][idx][0] + m_sided[role][idx][1];
      out[off + 0] = MathLog(1.0 + (double)current / 10.0);
      int persistence = 0;
      bool contiguous = true;
      int o = off + 1;
      for(int j = 0; j < 3; j++) {
         int bi = BinIndex(k - 10 * j);
         bool present = (bi >= 0 && m_sided_present[role][bi]);
         long total = present ? m_sided[role][bi][0] + m_sided[role][bi][1] : 0;
         double imbalance = (total > 0)
            ? side * (double)(m_sided[role][bi][0] - m_sided[role][bi][1]) / (double)total : 0.0;
         if(contiguous && present && imbalance > 0.0) persistence++;
         else contiguous = false;
         if(j > 0) {
            out[o++] = present ? 1.0 : 0.0;
            out[o++] = imbalance;
            out[o++] = MathLog(1.0 + (double)total / 10.0);
            out[o++] = present
               ? MathLog(1.0 + (double)current / 10.0) - MathLog(1.0 + (double)total / 10.0) : 0.0;
         }
      }
      out[o] = (double)persistence;
   }

public:
   QFCausalFeatures() { Reset(); }

   void Reset() {
      ArrayInitialize(m_sided, 0);
      ArrayInitialize(m_obs_pv, 0.0);
      ArrayInitialize(m_obs_volume, 0);
      ArrayInitialize(m_obs_count, 0);
      ArrayInitialize(m_obs_large, 0);
      ArrayInitialize(m_obs_high, 0.0);
      ArrayInitialize(m_obs_low, 0.0);
      ArrayInitialize(m_obs_last, 0.0);
      ArrayInitialize(m_obs_spread_sum, 0.0);
      ArrayInitialize(m_obs_spread_n, 0);
      ArrayInitialize(m_price_sided_pv, 0.0);
      ArrayInitialize(m_price_sided_vol, 0);
      ArrayInitialize(m_price_obs_pv, 0.0);
      ArrayInitialize(m_price_obs_vol, 0);
      for(int r = 0; r < 2; r++)
         for(int i = 0; i < QF_NBINS; i++) {
            m_sided_present[r][i] = false;
            m_obs_present[r][i] = false;
         }
      m_watermark_sec = -1;
      for(int r = 0; r < 2; r++) {
         m_q[r].rows = 0; m_q[r].rows_unknown_flags = 0;
         m_q[r].structural_rejected = 0; m_q[r].crossed_price_rejected = 0;
         m_q[r].invalid_time = 0; m_q[r].other_session_date = 0;
         m_q[r].outside_window = 0; m_q[r].quotes = 0;
         m_q[r].ambiguous_or_noside = 0;
         m_q[r].invalid_trade_price_or_qty = 0;
         m_q[r].sided_trades_in_bins = 0;
         m_q[r].observable_trades_in_bins = 0;
         m_q[r].spread_invalid_or_absent = 0;
      }
   }

   long WatermarkSec() const { return m_watermark_sec; }
   void Quality(const int role, QFQuality &q) const { q = m_q[role]; }

   // Ingere UM tick copy_ticks_* (ordem de captura preservada pelo
   // chamador). session_day = floor((epoch_sessao+shift)/86400) do dia
   // declarado; shift_seconds inteiro rotulado (hipotese do chamador).
   // Retorna false se a linha foi rejeitada/contada fora dos bins.
   bool Ingest(const int role, const long time_, const double bid,
               const double ask, const double last, const long volume,
               const long time_msc, const long flags,
               const double volume_real, const long shift_seconds,
               const long session_day) {
      if(role != QF_MINI && role != QF_FULL) return false;
      m_q[role].rows++;
      long known = (flags > 0) ? (flags & QF_KNOWN_MASK) : 0;
      long unknown = (flags > 0) ? (flags & ~QF_KNOWN_MASK) : 0;
      if(unknown != 0) m_q[role].rows_unknown_flags++;  // contado, nao removido
      bool structural = true;
      if(flags <= 0 || known == 0) structural = false;
      if(!MathIsValidNumber(bid) || !MathIsValidNumber(ask) ||
         !MathIsValidNumber(last) || !MathIsValidNumber(volume_real))
         structural = false;
      if(volume < 0 || volume_real < 0.0) structural = false;
      if(time_ <= 0 || time_msc <= 0) structural = false;
      else if(MathAbs((double)(time_msc / 1000 - time_)) > 1.0) structural = false;
      if((known & QF_FLAG_BID) != 0 && bid <= 0.0) structural = false;
      if((known & QF_FLAG_ASK) != 0 && ask <= 0.0) structural = false;
      if(bid < 0.0 || ask < 0.0 || last < 0.0) structural = false;
      if(bid > 0.0 && ask > 0.0 && ask < bid) {
         structural = false;
         m_q[role].crossed_price_rejected++;
      }
      if((known & QF_FLAG_LAST) != 0 && last <= 0.0) structural = false;
      if(!structural) { m_q[role].structural_rejected++; return false; }

      long shifted = time_ + shift_seconds;
      long day = (long)MathFloor((double)shifted / 86400.0);
      if(day != session_day) { m_q[role].other_session_date++; return false; }
      long sec = shifted - day * 86400;
      if(sec > m_watermark_sec) m_watermark_sec = sec;
      if(sec < QF_START_SEC || sec >= QF_END_SEC) {
         m_q[role].outside_window++;
         return false;
      }
      int k = (int)(sec - sec % 10);
      int idx = BinIndex(k);
      bool is_trade = ((known & (QF_FLAG_LAST | QF_FLAG_VOLUME)) != 0);
      bool buy = ((known & QF_FLAG_BUY) != 0);
      bool sell = ((known & QF_FLAG_SELL) != 0);
      long large_lot = (role == QF_MINI) ? 250 : 100;
      bool qty_ok = (last > 0.0 && volume_real > 0.0 &&
                     volume_real == MathFloor(volume_real) &&
                     volume == (long)volume_real);
      long qty = qty_ok ? (long)volume_real : 0;

      // --- Bin observavel: criado inclusive por cotacao (Python) ---
      if(!m_obs_present[role][idx]) {
         m_obs_present[role][idx] = true;
         m_obs_high[role][idx] = 0.0;
         m_obs_low[role][idx] = 0.0;
      }
      if(bid > 0.0 && ask > bid) {
         m_obs_spread_sum[role][idx] += ask - bid;
         m_obs_spread_n[role][idx]++;
      } else m_q[role].spread_invalid_or_absent++;

      if(!is_trade) { m_q[role].quotes++; return true; }
      if(!qty_ok) { m_q[role].invalid_trade_price_or_qty++; return false; }

      // Observavel: ambiguo/sem lado ENTRA (sem agressor).
      if(buy == sell) m_q[role].ambiguous_or_noside++;
      m_obs_pv[role][idx] += last * (double)qty;
      m_obs_volume[role][idx] += qty;
      m_obs_count[role][idx]++;
      if(qty >= large_lot) m_obs_large[role][idx] += qty;
      if(m_obs_count[role][idx] == 1 || last > m_obs_high[role][idx])
         m_obs_high[role][idx] = last;
      if(m_obs_count[role][idx] == 1 || last < m_obs_low[role][idx])
         m_obs_low[role][idx] = last;
      m_obs_last[role][idx] = last;
      m_q[role].observable_trades_in_bins++;
      if(role == QF_MINI) {
         int s = (int)(sec - QF_START_SEC);
         m_price_obs_pv[s] += last * (double)qty;
         m_price_obs_vol[s] += qty;
      }

      // Com lado: ambiguo/sem lado FORA, sem lado inventado.
      if(buy == sell) return true;
      int j = buy ? 0 : 1;
      m_sided_present[role][idx] = true;
      m_sided[role][idx][j] += qty;
      if(qty >= large_lot) m_sided[role][idx][j + 2] += qty;
      m_q[role].sided_trades_in_bins++;
      if(role == QF_MINI) {
         int s = (int)(sec - QF_START_SEC);
         m_price_sided_pv[s] += last * (double)qty;
         m_price_sided_vol[s] += qty;
      }
      return true;
   }

   // Aquecimento: bins presentes em [k-60,k] (observavel) e mascara
   // history k/k-10/k-20 (com lado). Ausencia NAO abstem: Python usa
   // 0/mascara; o contador expoe a cobertura p/ comparacao.
   void Warmup(const int k, int &obs_mini_present, int &obs_full_present,
               int &sided_history_mask) const {
      obs_mini_present = 0; obs_full_present = 0; sided_history_mask = 0;
      for(int d = 0; d <= 60; d += 10) {
         int idx = BinIndex(k - d);
         if(idx < 0) continue;
         if(m_obs_present[QF_MINI][idx] && m_obs_volume[QF_MINI][idx] > 0)
            obs_mini_present++;
         if(m_obs_present[QF_FULL][idx] && m_obs_volume[QF_FULL][idx] > 0)
            obs_full_present++;
      }
      for(int j = 0; j < 3; j++) {
         int idx = BinIndex(k - 10 * j);
         if(idx >= 0 && m_sided_present[QF_MINI][idx])
            sided_history_mask |= (1 << j);
      }
   }

   // Candidato original QF008. side=+1 compra / -1 venda.
   ENUM_QF_ABSTAIN Candidate(const int k, int &side) const {
      side = 0;
      int idx = BinIndex(k);
      if(idx < 0) return QF_ABSTAIN_BAD_K;
      if(k + 21 >= QF_END_SEC) return QF_ABSTAIN_END_OF_WINDOW;
      if(m_watermark_sec < k + 10) return QF_ABSTAIN_BIN_NOT_CLOSED;
      if(!m_sided_present[QF_MINI][idx]) return QF_ABSTAIN_NO_MINI_BIN;
      long d = m_sided[QF_MINI][idx][0] - m_sided[QF_MINI][idx][1];
      long v = m_sided[QF_MINI][idx][0] + m_sided[QF_MINI][idx][1];
      if(v <= 0 || MathAbs(d) * 5 < v) return QF_ABSTAIN_NOT_CANDIDATE;
      side = (d > 0) ? 1 : -1;
      return QF_OK;
   }

   int ArmLength(const int arm) const {
      if(arm == QF_ARM_MINI_ORIGINAL) return 4;
      if(arm == QF_ARM_PAIRED_ORIGINAL) return 7;
      if(arm == QF_ARM_MINI_EXTENDED) return 14;
      if(arm == QF_ARM_PAIRED_EXTENDED) return 27;
      return 0;
   }

   // Vetor de um braco (4/7/14/27) na ordem original do schema.
   ENUM_QF_ABSTAIN ArmFeatures(const int arm, const int k, const int side,
                               double &out[]) const {
      int len = ArmLength(arm);
      if(len == 0 || (side != 1 && side != -1)) return QF_ABSTAIN_BAD_K;
      int idx = BinIndex(k);
      if(idx < 0) return QF_ABSTAIN_BAD_K;
      if(k + 21 >= QF_END_SEC) return QF_ABSTAIN_END_OF_WINDOW;
      if(m_watermark_sec < k + 10) return QF_ABSTAIN_BIN_NOT_CLOSED;
      if(!m_sided_present[QF_MINI][idx]) return QF_ABSTAIN_NO_MINI_BIN;
      bool paired = (arm == QF_ARM_PAIRED_ORIGINAL ||
                     arm == QF_ARM_PAIRED_EXTENDED);
      if(paired && !m_sided_present[QF_FULL][idx])
         return QF_ABSTAIN_MISSING_FULL;
      ArrayResize(out, len);
      Base(QF_MINI, idx, side, out, 0);
      out[3] = (double)side;
      if(arm == QF_ARM_PAIRED_ORIGINAL) Base(QF_FULL, idx, side, out, 4);
      if(arm == QF_ARM_MINI_EXTENDED) History(QF_MINI, k, side, out, 4);
      if(arm == QF_ARM_PAIRED_EXTENDED) {
         History(QF_MINI, k, side, out, 4);
         Base(QF_FULL, idx, side, out, 14);
         History(QF_FULL, k, side, out, 17);
      }
      return QF_OK;
   }

   // Vetor observavel 21 (ordem FEATURE_NAMES do Python), sem agressor.
   ENUM_QF_ABSTAIN ObservableFeatures(const int k, const double tick,
                                      double &out[]) const {
      int idx = BinIndex(k);
      if(idx < 0 || tick <= 0.0) return QF_ABSTAIN_BAD_K;
      if(k + 21 >= QF_END_SEC) return QF_ABSTAIN_END_OF_WINDOW;
      if(m_watermark_sec < k + 10) return QF_ABSTAIN_BIN_NOT_CLOSED;
      if(!m_obs_present[QF_MINI][idx] || m_obs_volume[QF_MINI][idx] <= 0)
         return QF_ABSTAIN_NO_MINI_BIN;
      ArrayResize(out, 21);
      double vol = (double)m_obs_volume[QF_MINI][idx];
      double cnt = (double)m_obs_count[QF_MINI][idx];
      double vwap = ObsVwap(QF_MINI, idx);
      double hist_vol = 0.0, hist_cnt = 0.0;
      for(int d = 10; d <= 30; d += 10) {
         int hi = BinIndex(k - d);
         if(hi >= 0 && m_obs_present[QF_MINI][hi]) {
            hist_vol += (double)m_obs_volume[QF_MINI][hi];
            hist_cnt += (double)m_obs_count[QF_MINI][hi];
         }
      }
      double ss = 0.0; int nret = 0;
      for(int d = 0; d <= 50; d += 10) {
         int a = BinIndex(k - d), b = BinIndex(k - d - 10);
         if(a >= 0 && b >= 0 && m_obs_present[QF_MINI][a] &&
            m_obs_present[QF_MINI][b]) {
            double r = Ret(QF_MINI, k - d, 10);
            ss += r * r; nret++;
         }
      }
      double rng = m_obs_high[QF_MINI][idx] - m_obs_low[QF_MINI][idx];
      double fvol = m_obs_present[QF_FULL][idx]
                    ? (double)m_obs_volume[QF_FULL][idx] : 0.0;
      double fcnt = m_obs_present[QF_FULL][idx]
                    ? (double)m_obs_count[QF_FULL][idx] : 0.0;
      out[0]  = Ret(QF_MINI, k, 10);
      out[1]  = Ret(QF_MINI, k, 30);
      out[2]  = Ret(QF_MINI, k, 60);
      out[3]  = MathLog(1.0 + vol);
      out[4]  = MathLog(1.0 + cnt);
      out[5]  = vol / cnt;
      out[6]  = (double)m_obs_large[QF_MINI][idx] / vol;
      out[7]  = rng / tick;
      out[8]  = (m_obs_last[QF_MINI][idx] - vwap) / tick;
      out[9]  = (rng > 0.0)
                ? (m_obs_last[QF_MINI][idx] - m_obs_low[QF_MINI][idx]) / rng
                : 0.5;
      out[10] = (nret > 0) ? MathSqrt(ss) : 0.0;
      out[11] = (m_obs_spread_n[QF_MINI][idx] > 0)
                ? (m_obs_spread_sum[QF_MINI][idx] /
                   (double)m_obs_spread_n[QF_MINI][idx]) / tick : 0.0;
      out[12] = (hist_vol > 0.0) ? vol / hist_vol : 0.0;
      out[13] = (hist_cnt > 0.0) ? cnt / hist_cnt : 0.0;
      out[14] = Ret(QF_FULL, k, 10);
      out[15] = MathLog(1.0 + fvol);
      out[16] = MathLog(1.0 + fcnt);
      out[17] = (fvol > 0.0)
                ? (double)m_obs_large[QF_FULL][idx] / fvol : 0.0;
      out[18] = (m_obs_present[QF_FULL][idx] && m_obs_spread_n[QF_FULL][idx] > 0)
                ? (m_obs_spread_sum[QF_FULL][idx] /
                   (double)m_obs_spread_n[QF_FULL][idx]) / tick : 0.0;
      out[19] = fvol / vol;
      out[20] = Ret(QF_FULL, k, 10) - Ret(QF_MINI, k, 10);
      return QF_OK;
   }

   // Avaliacao (pos-desfecho): VWAP entrada k+11 / saida k+21.
   // sided=true: precos QF008 (so com lado); false: observavel.
   ENUM_QF_ABSTAIN EndpointVwaps(const int k, const bool sided,
                                 double &entry, double &exit_) const {
      entry = 0.0; exit_ = 0.0;
      int a = k + 11 - QF_START_SEC, b = k + 21 - QF_START_SEC;
      if(a < 0 || b >= QF_NSEC) return QF_ABSTAIN_MISSING_ENDPOINT;
      double pv_a = sided ? m_price_sided_pv[a] : m_price_obs_pv[a];
      long v_a  = sided ? m_price_sided_vol[a] : m_price_obs_vol[a];
      double pv_b = sided ? m_price_sided_pv[b] : m_price_obs_pv[b];
      long v_b  = sided ? m_price_sided_vol[b] : m_price_obs_vol[b];
      if(v_a <= 0 || v_b <= 0) return QF_ABSTAIN_MISSING_ENDPOINT;
      entry = pv_a / (double)v_a;
      exit_ = pv_b / (double)v_b;
      return QF_OK;
   }

   // Linha CSV p/ comparador Python: k,track,side,abstain,f0,...
   string FormatVector(const int k, const string track, const int side,
                       const int abstain, const double &features[]) const {
      string s = IntegerToString(k) + "," + track + "," +
                 IntegerToString(side) + "," + IntegerToString(abstain);
      for(int i = 0; i < ArraySize(features); i++)
         s += "," + DoubleToString(features[i], 17);
      return s;
   }
};

// Fixture sintetica rotulada (sem dado real): retorna nº de falhas.
// Chamavel pelo EA do Galego; nao e EA concorrente nem backtest.
int QF_CausalFeaturesSelfTest() {
   int fails = 0;
   QFCausalFeatures f;
   long day = 20742;                       // dia arbitrario rotulado
   long base = day * 86400 + 36900;        // 10:15:00 rotulado, shift 0
   // mini: BUY 300 + SELL 100 + ambiguo 50 (0x400 em todos)
   f.Ingest(QF_MINI, base + 1, 5639.5, 5640.5, 5640.0, 300, (base + 1) * 1000,
            1024 + 56, 300.0, 0, day);
   f.Ingest(QF_MINI, base + 2, 5640.0, 5641.0, 5640.5, 100, (base + 2) * 1000,
            1024 + 88, 100.0, 0, day);
   f.Ingest(QF_MINI, base + 3, 5640.0, 5641.0, 5640.5, 50, (base + 3) * 1000,
            1024 + 120, 50.0, 0, day);
   // cheio: BUY 150
   f.Ingest(QF_FULL, base + 1, 5639.5, 5640.5, 5640.0, 150, (base + 1) * 1000,
            1024 + 56, 150.0, 0, day);
   // tick futuro EXTREMO do alvo (k+11, duas pernas) nao pode mudar
   // feature do bin k (causalidade por prefixo, Chat 7749973265)
   double before[], after[];
   int side = 0;
   if(f.Candidate(36900, side) != QF_ABSTAIN_BIN_NOT_CLOSED) fails++;
   f.Ingest(QF_MINI, base + 10, 5640.0, 5641.0, 5640.5, 10,
            (base + 10) * 1000, 1024 + 56, 10.0, 0, day);
   if(f.Candidate(36900, side) != QF_OK || side != 1) fails++;
   if(f.ArmFeatures(QF_ARM_PAIRED_EXTENDED, 36900, side, before) != QF_OK ||
      ArraySize(before) != 27) fails++;
   if(MathAbs(before[0] - 0.5) > QF_FEATURE_TOL) fails++;  // (300-100)/400
   double obs_before[];
   if(f.ObservableFeatures(36900, 0.5, obs_before) != QF_OK) fails++;
   f.Ingest(QF_MINI, base + 11, 999999.5, 1000000.5, 1000000.0, 1000000,
            (base + 11) * 1000, 1024 + 56, 1000000.0, 0, day);
   f.Ingest(QF_FULL, base + 11, 999999.5, 1000000.5, 1000000.0, 1000000,
            (base + 11) * 1000, 1024 + 88, 1000000.0, 0, day);
   if(f.ArmFeatures(QF_ARM_PAIRED_EXTENDED, 36900, side, after) != QF_OK)
      fails++;
   for(int i = 0; i < 27; i++)
      if(MathAbs(before[i] - after[i]) > QF_FEATURE_TOL) fails++;
   double obs[];
   if(f.ObservableFeatures(36900, 0.5, obs) != QF_OK || ArraySize(obs) != 21)
      fails++;
   for(int i = 0; i < 21; i++)
      if(MathAbs(obs_before[i] - obs[i]) > QF_FEATURE_TOL) fails++;
   if(MathAbs(obs[5] - 450.0 / 3.0) > 1e-9) fails++;  // ambiguo entra: 450/3
   int om, of, mask;
   f.Warmup(36900, om, of, mask);
   if(mask != 1) fails++;                              // so k presente
   double entry, exit_;
   if(f.EndpointVwaps(36900, true, entry, exit_) !=
      QF_ABSTAIN_MISSING_ENDPOINT) fails++;            // sem k+21 ainda
   return fails;
}
//+------------------------------------------------------------------+
