import baostock as bs
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import time
import warnings
import os
from typing import List, Dict, Optional
import traceback
from tqdm import tqdm

warnings.filterwarnings('ignore')


class BatchPatternAnalyzer:
    """批量形态分析器 - 筛选涨停后出现十字星且收盘价低于涨停实体中点的股票（允许不同日）"""

    def __init__(self, top_n: int = 15):
        self.top_n = top_n
        self.max_retries = 3
        self.request_delay = 0.2
        self.min_data_days = 10

        # 选股参数
        self.lookback_days = 5
        self.up_limit = 0.095                     # 涨停阈值（9.5%）
        self.turn_min = 4.0                        # 换手率下限（%）
        self.turn_max = 6.0                        # 换手率上限（%）
        self.cross_threshold = 0.01                # 十字星判定阈值

        self.is_logged_in = False

    def login(self) -> bool:
        """登录baostock"""
        try:
            print("正在连接baostock服务器...")
            lg = bs.login()
            if lg.error_code != '0':
                print(f"登录失败: {lg.error_msg}")
                time.sleep(2)
                lg = bs.login()
                if lg.error_code != '0':
                    print(f"重试登录失败: {lg.error_msg}")
                    return False
            self.is_logged_in = True
            print("✅ 登录成功")
            return True
        except Exception as e:
            print(f"登录异常: {e}")
            return False

    def logout(self):
        """登出baostock"""
        if self.is_logged_in:
            try:
                bs.logout()
                print("✅ 已登出")
                self.is_logged_in = False
            except Exception as e:
                print(f"登出异常: {e}")

    def read_stock_codes_from_csv(self, csv_path: str, code_column: str = 'code') -> List[str]:
        """从CSV文件读取股票代码列表"""
        stock_codes = []
        if not os.path.exists(csv_path):
            print(f"❌ 文件不存在: {csv_path}")
            return stock_codes
        try:
            encodings = ['utf-8', 'gbk', 'gb2312', 'utf-8-sig', 'latin-1']
            for encoding in encodings:
                try:
                    df = pd.read_csv(csv_path, encoding=encoding)
                    print(f"✅ 使用 {encoding} 编码读取成功")
                    if code_column not in df.columns:
                        for col in df.columns:
                            col_lower = str(col).lower()
                            if 'code' in col_lower or '股票代码' in col_lower or 'symbol' in col_lower:
                                code_column = col
                                break
                        else:
                            code_column = df.columns[0]
                            print(f"⚠️  未找到股票代码列，使用第一列: {code_column}")
                    codes = df[code_column].astype(str).str.strip()
                    for code in codes:
                        if pd.isna(code) or code == 'nan' or code == '':
                            continue
                        code_str = str(code).strip()
                        code_str = code_str.replace('"', '').replace("'", "").replace(" ", "")
                        if not code_str.startswith(('sh.', 'sz.', 'bj.')):
                            if code_str.startswith('6'):
                                code_str = f'sh.{code_str}'
                            elif code_str.startswith('0') or code_str.startswith('3'):
                                code_str = f'sz.{code_str}'
                            elif code_str.startswith('8'):
                                code_str = f'bj.{code_str}'
                            elif len(code_str) == 6 and code_str.isdigit():
                                code_str = f'sh.{code_str}'
                            else:
                                print(f"⚠️  无法识别股票代码格式: {code}")
                                continue
                        stock_codes.append(code_str)
                    print(f"📊 从CSV读取了 {len(stock_codes)} 个股票代码")
                    return stock_codes
                except (UnicodeDecodeError, Exception):
                    continue
            print("❌ 无法读取CSV文件")
            return []
        except Exception as e:
            print(f"❌ 读取CSV文件失败: {e}")
            traceback.print_exc()
            return []

    def get_stock_data(self, code: str, end_date: str) -> Optional[pd.DataFrame]:
        """获取包含足够字段的日线数据"""
        start_date = (datetime.strptime(end_date, '%Y-%m-%d') -
                      timedelta(days=30)).strftime('%Y-%m-%d')
        for retry in range(self.max_retries):
            try:
                time.sleep(self.request_delay)
                rs = bs.query_history_k_data_plus(
                    code,
                    "date,code,open,close,volume,amount,turn,preclose",
                    start_date=start_date,
                    end_date=end_date,
                    frequency="d",
                    adjustflag="3"
                )
                if rs.error_code != '0':
                    if retry < self.max_retries - 1:
                        time.sleep(1)
                        continue
                    return None
                data_list = []
                while (rs.error_code == '0') & rs.next():
                    data_list.append(rs.get_row_data())
                if not data_list:
                    return None
                df = pd.DataFrame(data_list, columns=['date', 'code', 'open', 'close',
                                                      'volume', 'amount', 'turn', 'preclose'])
                for col in ['open', 'close', 'volume', 'amount', 'turn', 'preclose']:
                    df[col] = pd.to_numeric(df[col], errors='coerce')
                df['date'] = pd.to_datetime(df['date'], errors='coerce')
                df = df.dropna(subset=['date', 'close'])
                df = df.sort_values('date')
                if len(df) < self.min_data_days:
                    return None
                return df
            except Exception as e:
                if retry < self.max_retries - 1:
                    time.sleep(2)
                    continue
                return None
        return None

    def get_stock_name(self, code: str) -> str:
        """获取股票名称"""
        for attempt in range(self.max_retries):
            try:
                rs = bs.query_stock_basic(code=code)
                if rs.error_code == '0' and rs.next():
                    name = rs.get_row_data()[1]
                    if name:
                        return name
            except Exception:
                if attempt < self.max_retries - 1:
                    time.sleep(0.5)
                    continue
        return "未知"

    def is_limit_up(self, row: pd.Series) -> bool:
        """判断是否为涨停（非一字板）"""
        if pd.isna(row['preclose']) or row['preclose'] == 0:
            return False
        pct = (row['close'] - row['preclose']) / row['preclose']
        return pct >= self.up_limit and row['open'] < row['close']

    def is_cross(self, row: pd.Series) -> bool:
        """判断是否为十字星（开盘价与收盘价极为接近）"""
        if pd.isna(row['open']) or pd.isna(row['close']) or row['close'] == 0:
            return False
        ratio = row['open'] / row['close']
        return abs(ratio - 1.0) < self.cross_threshold

    def analyze_single_stock(self, code: str, end_date: str) -> Optional[Dict]:
        """分析单只股票是否符合新条件（允许十字星和低于中点不同日）"""
        try:
            df = self.get_stock_data(code, end_date)
            if df is None or len(df) < self.lookback_days + 2:
                return None

            recent = df.tail(self.lookback_days).copy()
            recent['pct'] = (recent['close'] - recent['preclose']) / recent['preclose']

            # 遍历最近五天，寻找符合条件的涨停日
            for idx in recent.index:
                row = recent.loc[idx]
                if not self.is_limit_up(row):
                    continue
                if pd.isna(row['turn']) or not (self.turn_min <= row['turn'] <= self.turn_max):
                    continue

                pos = df.index.get_loc(idx)
                if pos + 1 >= len(df):
                    continue

                mid_up = (row['open'] + row['close']) / 2
                after_limit = df.iloc[pos+1:]

                found_cross = False
                found_below_mid = False
                cross_date = None
                below_mid_date = None
                below_mid_diff = None

                for _, day in after_limit.iterrows():
                    if not found_cross and self.is_cross(day):
                        found_cross = True
                        cross_date = day['date'].strftime('%Y-%m-%d')
                    if not found_below_mid and day['close'] < mid_up:
                        found_below_mid = True
                        below_mid_date = day['date'].strftime('%Y-%m-%d')
                        below_mid_diff = mid_up - day['close']
                    if found_cross and found_below_mid:
                        break

                if found_cross and found_below_mid:
                    name = self.get_stock_name(code)
                    turn_diff = abs(row['turn'] - 5.0)

                    result = {
                        '股票代码': code,
                        '股票名称': name,
                        '分析日期': end_date,
                        '涨停日期': row['date'].strftime('%Y-%m-%d'),
                        '涨停换手率': round(row['turn'], 2),
                        '涨停涨幅': round(row['pct'] * 100, 2),
                        '十字星日期': cross_date,
                        '低于中点日期': below_mid_date,
                        '涨停实体中点': round(mid_up, 2),
                        '低于中点差值': round(below_mid_diff, 2),
                        '换手率差距': round(turn_diff, 2)
                    }
                    return result
            return None
        except Exception as e:
            return None

    def batch_analyze_stocks(self, stock_codes: List[str], end_date: str) -> List[Dict]:
        """批量分析，返回所有符合条件的股票"""
        results = []
        failed_codes = []

        print(f"开始批量分析 {len(stock_codes)} 只股票...")
        print(f"分析日期: {end_date}")
        print("选股策略:")
        print("  1. 过去5日内出现涨停（非一字板）")
        print("  2. 涨停当日换手率 4% ~ 6%")
        print("  3. 涨停后任意交易日出现十字星")
        print("  4. 涨停后任意交易日收盘价低于涨停实体中点")
        print("  （十字星和低于中点可以不同日）")
        print("-" * 80)

        with tqdm(total=len(stock_codes), desc="分析进度", unit="只") as pbar:
            for i, code in enumerate(stock_codes):
                pbar.set_description(f"分析 {code}")

                result = self.analyze_single_stock(code, end_date)
                if result:
                    results.append(result)
                else:
                    failed_codes.append(code)

                pbar.update(1)

                if (i + 1) % 20 == 0 or (i + 1) == len(stock_codes):
                    pbar.set_postfix({
                        '成功': len(results),
                        '失败': len(failed_codes),
                        '成功率': f"{len(results)/(i+1)*100:.1f}%"
                    })

        # 排序：按换手率与5%的差距升序，差距相同则按低于中点差值降序
        results.sort(key=lambda x: (x['换手率差距'], -x['低于中点差值']))

        print(f"\n✅ 批量分析完成!")
        print(f"成功分析: {len(results)}/{len(stock_codes)} 只股票符合条件")
        print(f"将输出前 {self.top_n} 支股票（按换手率接近5%排序）")

        if failed_codes:
            print(f"失败股票: {len(failed_codes)} 只")
            if len(failed_codes) <= 10:
                for code in failed_codes:
                    print(f"  - {code}")

        return results

    def save_top_stock_codes(self, results: List[Dict], output_dir: str, timestamp: str):
        """保存前N支股票的代码到文本文件，并打印到控制台"""
        if not results:
            print("❌ 没有符合条件的股票")
            return

        top_stocks = results[:self.top_n]
        file_path = os.path.join(output_dir, f'top_{self.top_n}_stock_codes_{timestamp}.txt')
        try:
            with open(file_path, 'w', encoding='utf-8') as f:
                for stock in top_stocks:
                    f.write(stock['股票代码'] + '\n')
            print(f"\n✅ 前{self.top_n}支股票代码已保存到: {file_path}")

            print(f"\n📋 前{self.top_n}支股票代码（按换手率接近5%排序）:")
            for i, stock in enumerate(top_stocks, 1):
                print(f"{i}. {stock['股票代码']} ({stock['股票名称']}) "
                      f"涨停换手率: {stock['涨停换手率']}% "
                      f"十字星日: {stock['十字星日期']} "
                      f"低于中点日: {stock['低于中点日期']} "
                      f"低于中点差值: {stock['低于中点差值']:.2f}")
        except Exception as e:
            print(f"❌ 保存股票代码失败: {e}")

    def save_results_to_csv(self, results: List[Dict], output_path: str):
        """保存详细结果到CSV"""
        if not results:
            return
        df = pd.DataFrame(results)
        if '换手率差距' in df.columns:
            df.drop(columns=['换手率差距'], inplace=True)
        output_dir = os.path.dirname(output_path)
        if output_dir and not os.path.exists(output_dir):
            os.makedirs(output_dir)
        try:
            df.to_csv(output_path, index=False, encoding='utf-8-sig')
            print(f"✅ 详细结果已保存到: {output_path}")
            print(f"📊 共保存 {len(df)} 条记录")
        except Exception as e:
            print(f"❌ 保存详细结果失败: {e}")

    def save_simplified_results(self, results: List[Dict], output_path: str):
        """保存简化版结果（核心信息）"""
        if not results:
            return
        simplified = [{
            '股票代码': r['股票代码'],
            '股票名称': r['股票名称'],
            '涨停日期': r['涨停日期'],
            '涨停换手率': r['涨停换手率'],
            '十字星日期': r['十字星日期'],
            '低于中点日期': r['低于中点日期'],
            '低于中点差值': r['低于中点差值']
        } for r in results]
        df = pd.DataFrame(simplified)
        output_dir = os.path.dirname(output_path)
        if output_dir and not os.path.exists(output_dir):
            os.makedirs(output_dir)
        try:
            df.to_csv(output_path, index=False, encoding='utf-8-sig')
            print(f"✅ 简化版结果已保存到: {output_path}")
        except Exception as e:
            print(f"❌ 保存简化版结果失败: {e}")

    def generate_analysis_report(self, results: List[Dict], output_dir: str, timestamp: str):
        """生成分析报告"""
        if not results:
            return
        df = pd.DataFrame(results)
        total = len(df)

        turn_mean = df['涨停换手率'].mean()
        turn_std = df['涨停换手率'].std()

        report_lines = []
        report_lines.append("=" * 80)
        report_lines.append("涨停后十字星选股分析报告（允许不同日）")
        report_lines.append("=" * 80)
        report_lines.append(f"生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        report_lines.append(f"分析日期: {df['分析日期'].iloc[0] if not df.empty else '未知'}")
        report_lines.append(f"符合条件股票总数: {total}")
        report_lines.append(f"输出数量 (top_n): {self.top_n}")
        report_lines.append("")
        report_lines.append("【选股参数】")
        report_lines.append(f"过去交易日范围: {self.lookback_days}天")
        report_lines.append(f"涨停阈值: ≥{self.up_limit*100}%")
        report_lines.append(f"换手率范围: {self.turn_min}% ~ {self.turn_max}%")
        report_lines.append(f"十字星判定阈值: |开盘/收盘-1| < {self.cross_threshold}")
        report_lines.append("")
        report_lines.append("【统计信息】")
        report_lines.append(f"平均涨停换手率: {turn_mean:.2f}%")
        report_lines.append(f"换手率标准差: {turn_std:.2f}%")
        report_lines.append("")
        report_lines.append("【前10名详细信息】")
        if not df.empty:
            top10 = df.head(10)
            report_lines.append(f"{'排名':<4} {'代码':<10} {'名称':<8} {'涨停日':<10} {'换手率%':<8} {'十字星日':<10} {'低于中点日':<10} {'低于中点':<8}")
            report_lines.append("-" * 80)
            for i, (_, row) in enumerate(top10.iterrows(), 1):
                report_lines.append(f"{i:<4} {row['股票代码']:<10} {row['股票名称']:<8} "
                                  f"{row['涨停日期']:<10} {row['涨停换手率']:<8} "
                                  f"{row['十字星日期']:<10} {row['低于中点日期']:<10} "
                                  f"{row['低于中点差值']:<8.2f}")

        report_path = os.path.join(output_dir, f'分析报告_{timestamp}.txt')
        try:
            with open(report_path, 'w', encoding='utf-8') as f:
                f.write("\n".join(report_lines))
            print(f"📝 分析报告已保存: {report_path}")
        except Exception as e:
            print(f"❌ 保存分析报告失败: {e}")

    def run_batch_analysis(self, csv_path: str, end_date: str = None,
                           code_column: str = 'code', output_dir: str = 'output'):
        """运行批量分析"""
        if end_date is None:
            end_date = datetime.now().strftime('%Y-%m-%d')

        print("=" * 80)
        print("📈 涨停后十字星选股系统（允许不同日）")
        print("=" * 80)
        print(f"输入文件: {csv_path}")
        print(f"分析日期: {end_date}")
        print(f"输出目录: {output_dir}")
        print("选股策略：过去5日内涨停（非一字板）+ 换手率约5% + 后续出现十字星 + 后续收盘低于涨停实体中点")
        print("=" * 80)

        if not self.login():
            return

        try:
            stock_codes = self.read_stock_codes_from_csv(csv_path, code_column)
            if not stock_codes:
                print("❌ 未读取到股票代码")
                return

            results = self.batch_analyze_stocks(stock_codes, end_date)
            if not results:
                print("❌ 没有符合条件的股票")
                return

            os.makedirs(output_dir, exist_ok=True)
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')

            self.save_top_stock_codes(results, output_dir, timestamp)

            detailed_path = os.path.join(output_dir, f'详细结果_{timestamp}.csv')
            self.save_results_to_csv(results, detailed_path)

            simplified_path = os.path.join(output_dir, f'简化结果_{timestamp}.csv')
            self.save_simplified_results(results, simplified_path)

            self.generate_analysis_report(results, output_dir, timestamp)

            print("\n" + "=" * 80)
            print("🎉 批量分析任务完成!")
            print("=" * 80)
            print(f"📁 详细结果: {detailed_path}")
            print(f"📄 简化结果: {simplified_path}")
            print(f"🔖 前{self.top_n}支代码: {os.path.join(output_dir, f'top_{self.top_n}_stock_codes_{timestamp}.txt')}")
            print("=" * 80)

        except KeyboardInterrupt:
            print("\n⚠️  用户中断分析")
        except Exception as e:
            print(f"\n❌ 分析过程中出错: {e}")
            traceback.print_exc()
        finally:
            self.logout()


def create_sample_csv():
    """创建示例CSV文件"""
    sample_data = {
        'code': [
            'sh.600000', 'sz.000001', 'sh.600036', 'sz.000858', 'sz.000333',
            'sh.600519', 'sz.000002', 'sh.601318', 'sz.000651', 'sh.601166',
            'sh.600030', 'sz.000776', 'sh.600048', 'sz.002415', 'sz.002475',
            'sh.600276', 'sz.300750', 'sh.600887', 'sz.002304', 'sh.601888'
        ],
        'name': [
            '浦发银行', '平安银行', '招商银行', '五粮液', '美的集团',
            '贵州茅台', '万科A', '中国平安', '格力电器', '兴业银行',
            '中信证券', '广发证券', '保利发展', '海康威视', '立讯精密',
            '恒瑞医药', '宁德时代', '伊利股份', '洋河股份', '中国中免'
        ]
    }
    df = pd.DataFrame(sample_data)
    output_path = 'stock_list.csv'
    df.to_csv(output_path, index=False, encoding='utf-8-sig')
    print(f"✅ 示例CSV文件已创建: {output_path}")
    print(f"包含 {len(df)} 只股票代码")
    return output_path


def main():
    """主函数"""
    print("=" * 80)
    print("📈 涨停后十字星选股系统")
    print("=" * 80)
    print("功能说明:")
    print("1. 从CSV文件读取股票代码")
    print("2. 筛选过去5日内涨停（非一字板）且换手率约5%的股票")
    print("3. 要求涨停后任意交易日出现十字星")
    print("4. 要求涨停后任意交易日收盘价低于涨停实体中点")
    print("5. 十字星和低于中点可在不同交易日")
    print("6. 按换手率接近5%的程度排序，输出前N支股票代码")
    print("=" * 80)

    top_n = input("请输入要筛选的股票数量（默认15）: ").strip()
    if top_n.isdigit():
        top_n = int(top_n)
    else:
        top_n = 15

    analyzer = BatchPatternAnalyzer(top_n=top_n)

    while True:
        print("\n" + "=" * 80)
        print("请选择操作:")
        print("1. 运行批量分析")
        print("2. 创建示例CSV文件")
        print("3. 测试单只股票")
        print("4. 查看输出目录")
        print("5. 退出")
        print("-" * 80)

        choice = input("请输入选择 (1-5): ").strip()

        if choice == "1":
            csv_path = input("请输入CSV文件路径: ").strip()
            if not csv_path:
                print("❌ 请输入文件路径")
                continue
            if not os.path.exists(csv_path):
                print(f"❌ 文件不存在: {csv_path}")
                continue
            code_column = input("请输入股票代码列名（默认: code）: ").strip()
            if not code_column:
                code_column = 'code'
            end_date = input("请输入分析日期（YYYY-MM-DD，回车使用今天）: ").strip()
            if end_date:
                try:
                    datetime.strptime(end_date, '%Y-%m-%d')
                except ValueError:
                    print("❌ 日期格式错误，请使用 YYYY-MM-DD 格式")
                    continue
            else:
                end_date = None
            output_dir = input("请输入输出目录（默认: output）: ").strip()
            if not output_dir:
                output_dir = 'output'

            print(f"\n开始批量分析...")
            analyzer.run_batch_analysis(
                csv_path=csv_path,
                end_date=end_date,
                code_column=code_column,
                output_dir=output_dir
            )

        elif choice == "2":
            sample_path = create_sample_csv()
            print(f"\n示例文件已创建: {sample_path}")

        elif choice == "3":
            code = input("请输入股票代码 (如: sh.600000): ").strip()
            if not code:
                print("❌ 股票代码不能为空")
                continue
            end_date = input("请输入分析日期 (YYYY-MM-DD，回车使用今天): ").strip()
            if not end_date:
                end_date = datetime.now().strftime('%Y-%m-%d')

            print(f"\n测试分析 {code}...")
            if not analyzer.login():
                continue
            try:
                result = analyzer.analyze_single_stock(code, end_date)
                if result:
                    print("\n" + "=" * 60)
                    print(f"✅ 股票符合条件: {result['股票代码']} {result['股票名称']}")
                    print("=" * 60)
                    print(f"涨停日期: {result['涨停日期']}")
                    print(f"涨停换手率: {result['涨停换手率']}%")
                    print(f"涨停涨幅: {result['涨停涨幅']}%")
                    print(f"十字星日期: {result['十字星日期']}")
                    print(f"低于中点日期: {result['低于中点日期']}")
                    print(f"涨停实体中点: {result['涨停实体中点']}")
                    print(f"低于中点差值: {result['低于中点差值']}")
                else:
                    print("❌ 不符合条件或数据不足")
            finally:
                analyzer.logout()

        elif choice == "4":
            output_dir = 'output'
            if os.path.exists(output_dir):
                files = os.listdir(output_dir)
                if files:
                    print(f"\n输出目录内容 ({output_dir}/):")
                    txt_files = [f for f in files if f.endswith('.txt') and 'stock_codes' in f]
                    csv_files = [f for f in files if f.endswith('.csv')]
                    if txt_files:
                        print("\n🔖 股票代码文件:")
                        for file in sorted(txt_files, reverse=True)[:5]:
                            file_path = os.path.join(output_dir, file)
                            size = os.path.getsize(file_path) / 1024
                            mtime = datetime.fromtimestamp(os.path.getmtime(file_path))
                            print(f"  {file} ({size:.1f}KB, {mtime:%m-%d %H:%M})")
                    if csv_files:
                        print("\n📊 CSV文件:")
                        for file in sorted(csv_files, reverse=True)[:5]:
                            file_path = os.path.join(output_dir, file)
                            size = os.path.getsize(file_path) / 1024
                            mtime = datetime.fromtimestamp(os.path.getmtime(file_path))
                            print(f"  {file} ({size:.1f}KB, {mtime:%m-%d %H:%M})")
                else:
                    print("目录为空")
            else:
                print("输出目录不存在")

        elif choice == "5":
            print("👋 谢谢使用，再见！")
            break

        else:
            print("❌ 无效选择，请重新输入")


if __name__ == "__main__":
    os.makedirs('output', exist_ok=True)
    main()