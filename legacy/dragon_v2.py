import baostock as bs
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import time
import warnings
import os
import csv
from typing import List, Dict, Optional
import traceback
from tqdm import tqdm

warnings.filterwarnings('ignore')


class ZTPullbackAnalyzer:
    """
    涨停后回调+十字星筛选器
    条件：
    1. 过去5个交易日内出现涨停（涨幅≥9.5%）且非一字板（开盘价<收盘价）
    2. 涨停当天换手率约5%（可配置范围）
    3. 最新收盘价低于涨停实体中点（(开盘+收盘)/2）
    4. 涨停后出现过十字星（|开盘/收盘-1|<0.01）
    """

    def __init__(self, zt_pct_threshold: float = 9.5, turn_min: float = 4.0, turn_max: float = 6.0,
                 star_ratio_threshold: float = 0.01):
        self.max_retries = 3
        self.request_delay = 0.2
        self.is_logged_in = False
        # 可调参数
        self.zt_pct_threshold = zt_pct_threshold          # 涨停最小涨幅(%)
        self.turn_min = turn_min                           # 换手率下限(%)
        self.turn_max = turn_max                           # 换手率上限(%)
        self.star_ratio_threshold = star_ratio_threshold   # 十字星判定阈值(|开盘/收盘-1|)

    # -------------------- 基础登录/登出 --------------------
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

    # -------------------- CSV读取 --------------------
    def read_stock_codes_from_csv(self, csv_path: str, code_column: str = 'code') -> List[str]:
        """从CSV文件读取股票代码"""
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

            # 如果pandas读取失败，尝试用csv模块
            print("尝试使用csv模块读取...")
            for encoding in encodings:
                try:
                    with open(csv_path, 'r', encoding=encoding, errors='ignore') as f:
                        reader = csv.reader(f)
                        try:
                            header = next(reader)
                        except StopIteration:
                            continue

                        code_col_idx = 0
                        for i, col in enumerate(header):
                            col_lower = str(col).lower()
                            if 'code' in col_lower or '股票代码' in col_lower or 'symbol' in col_lower:
                                code_col_idx = i
                                break

                        for row in reader:
                            if len(row) > code_col_idx:
                                code = str(row[code_col_idx]).strip()
                                if code and code != 'nan':
                                    if not code.startswith(('sh.', 'sz.', 'bj.')):
                                        if code.startswith('6'):
                                            code = f'sh.{code}'
                                        elif code.startswith('0') or code.startswith('3'):
                                            code = f'sz.{code}'
                                        elif code.startswith('8'):
                                            code = f'bj.{code}'
                                        elif len(code) == 6 and code.isdigit():
                                            code = f'sh.{code}'
                                        else:
                                            continue
                                    stock_codes.append(code)

                    if stock_codes:
                        print(f"✅ 使用 {encoding} 编码读取到 {len(stock_codes)} 个代码")
                        return stock_codes

                except Exception:
                    continue

            print("❌ 无法读取CSV文件")
            return []

        except Exception as e:
            print(f"❌ 读取CSV文件失败: {e}")
            traceback.print_exc()
            return []

    # -------------------- 数据获取 --------------------
    def get_stock_data_ohlc(self, code: str, end_date: str, days: int = 30) -> Optional[pd.DataFrame]:
        """
        获取股票历史日线数据（包含所需字段）
        :param code: 股票代码
        :param end_date: 截止日期
        :param days: 需要的数据天数（实际会多请求一些以确保足够）
        :return: DataFrame包含 date,open,high,low,close,preclose,volume,turn
        """
        start_date = (datetime.strptime(end_date, '%Y-%m-%d') - timedelta(days=days*2)).strftime('%Y-%m-%d')
        fields = "date,code,open,high,low,close,preclose,volume,turn"
        for retry in range(self.max_retries):
            try:
                time.sleep(self.request_delay)
                rs = bs.query_history_k_data_plus(
                    code,
                    fields,
                    start_date=start_date,
                    end_date=end_date,
                    frequency="d",
                    adjustflag="3"  # 后复权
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
                df = pd.DataFrame(data_list, columns=fields.split(','))
                numeric_cols = ['open','high','low','close','preclose','volume','turn']
                for col in numeric_cols:
                    df[col] = pd.to_numeric(df[col], errors='coerce')
                df['date'] = pd.to_datetime(df['date'])
                df = df.dropna(subset=['date','high','low','close','preclose','turn'])
                df = df.sort_values('date')
                # 只保留需要的天数
                if len(df) > days:
                    df = df.tail(days)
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

    # -------------------- 单只股票分析 --------------------
    def analyze_zt_pullback(self, code: str, end_date: str) -> Optional[Dict]:
        """
        分析单只股票是否满足涨停后回调+十字星条件
        :return: 满足条件返回结果字典，否则返回None
        """
        try:
            # 获取数据，至少需要30天以确保有足够交易日
            df = self.get_stock_data_ohlc(code, end_date, days=30)
            if df is None or len(df) < 10:  # 至少10天数据才合理
                return None

            # 计算每日涨幅（百分比）
            df['pct'] = (df['close'] - df['preclose']) / df['preclose'] * 100

            # 找到end_date对应的行（可能因为停牌不存在）
            end_date_ts = pd.Timestamp(end_date)
            if end_date_ts not in df['date'].values:
                return None
            end_idx = df[df['date'] == end_date_ts].index[0]

            # 获取end_date之前的所有行（不含end_date）
            prev_df = df.loc[:end_idx-1].copy() if end_idx > 0 else pd.DataFrame()
            if len(prev_df) == 0:
                return None

            # 取最近5个交易日（从后往前）
            recent_prev = prev_df.tail(5)

            # 遍历寻找涨停日（从最新一天向过去找，取最近的一个）
            zt_row = None
            for idx in reversed(recent_prev.index):
                row = recent_prev.loc[idx]
                # 涨停条件：涨幅≥阈值 且 非一字板（开盘<收盘） 且 换手率在范围内
                if (row['pct'] >= self.zt_pct_threshold and
                    row['open'] < row['close'] and
                    self.turn_min <= row['turn'] <= self.turn_max):
                    zt_row = row
                    break

            if zt_row is None:
                return None

            zt_date = zt_row['date']
            zt_open = zt_row['open']
            zt_close = zt_row['close']
            zt_turn = zt_row['turn']
            mid_point = (zt_open + zt_close) / 2

            # 检查最新收盘价是否低于实体中点
            latest_close = df.loc[end_idx, 'close']
            if latest_close >= mid_point:
                return None

            # 检查涨停之后是否出现过十字星（从涨停次日到最新日）
            star_row = None
            for idx in range(zt_row.name + 1, end_idx + 1):
                row = df.loc[idx]
                # 十字星条件：|开盘/收盘-1| < 阈值
                if abs(row['open'] / row['close'] - 1) < self.star_ratio_threshold:
                    star_row = row
                    # 可记录第一个或最后一个，这里记录最后一个（最近）
                    # 如果想记录第一个，可 break；这里记录最后一个，继续遍历
                    # 保留最后一个出现的
                    star_row = row  # 每次覆盖，最后保留最晚的

            if star_row is None:
                return None

            # 满足所有条件，构建结果
            result = {
                '股票代码': code,
                '股票名称': self.get_stock_name(code),
                '分析日期': end_date,
                '涨停日期': zt_date.strftime('%Y-%m-%d'),
                '涨停开盘': round(zt_open, 2),
                '涨停收盘': round(zt_close, 2),
                '涨停换手率(%)': round(zt_turn, 2),
                '实体中点': round(mid_point, 2),
                '当前收盘价': round(latest_close, 2),
                '当前低于中点': latest_close < mid_point,
                '十字星出现日期': star_row['date'].strftime('%Y-%m-%d'),
                '十字星开盘': round(star_row['open'], 2),
                '十字星收盘': round(star_row['close'], 2),
                '十字星开收比': round(star_row['open']/star_row['close'], 4)
            }
            return result

        except Exception as e:
            # 调试时可取消注释
            # print(f"分析 {code} 异常: {e}")
            # traceback.print_exc()
            return None

    # -------------------- 批量分析 --------------------
    def batch_analyze_zt(self, stock_codes: List[str], end_date: str) -> List[Dict]:
        """批量分析涨停后回调+十字星的股票"""
        results = []
        failed_codes = []

        print(f"开始批量分析 {len(stock_codes)} 只股票的涨停后回调+十字星条件...")
        print(f"分析日期: {end_date}")
        print("条件:")
        print(f"  1. 过去5个交易日内出现涨停（涨幅≥{self.zt_pct_threshold}%）且非一字板")
        print(f"  2. 涨停当天换手率在 {self.turn_min}%~{self.turn_max}% 之间")
        print("  3. 最新收盘价低于涨停实体中点")
        print(f"  4. 涨停后出现过十字星（|开盘/收盘-1| < {self.star_ratio_threshold}）")
        print("-" * 80)

        with tqdm(total=len(stock_codes), desc="分析进度", unit="只") as pbar:
            for i, code in enumerate(stock_codes):
                pbar.set_description(f"分析 {code}")

                result = self.analyze_zt_pullback(code, end_date)
                if result:
                    results.append(result)
                else:
                    failed_codes.append(code)

                pbar.update(1)

                if (i + 1) % 20 == 0 or (i + 1) == len(stock_codes):
                    pbar.set_postfix({
                        '满足': len(results),
                        '失败': len(failed_codes),
                        '成功率': f"{len(results)/(i+1)*100:.1f}%"
                    })

        print(f"\n✅ 批量分析完成!")
        print(f"满足条件的股票: {len(results)}/{len(stock_codes)} 只")
        return results

    # -------------------- 保存结果 --------------------
    def save_zt_results(self, results: List[Dict], output_dir: str, timestamp: str):
        """保存涨停后回调分析结果"""
        if not results:
            print("❌ 没有满足条件的股票")
            return

        df = pd.DataFrame(results)
        # 选择主要列保存为CSV
        cols = ['股票代码', '股票名称', '分析日期', '涨停日期', '涨停开盘', '涨停收盘',
                '涨停换手率(%)', '实体中点', '当前收盘价', '十字星出现日期', '十字星开收比']
        df_display = df[cols].copy()
        df_display = df_display.sort_values('涨停换手率(%)', ascending=False)

        csv_path = os.path.join(output_dir, f'涨停后回调_十字星_{timestamp}.csv')
        try:
            df_display.to_csv(csv_path, index=False, encoding='utf-8-sig')
            print(f"✅ 结果已保存到: {csv_path}")
            print(f"📊 共 {len(df_display)} 只股票")
            if len(df_display) > 0:
                print("\n🏆 满足条件的股票列表（按涨停换手率排序）:")
                print(df_display.head(10).to_string(index=False))
        except Exception as e:
            print(f"❌ 保存CSV失败: {e}")

        # 保存详细结果到文本文件
        txt_path = os.path.join(output_dir, f'涨停后回调_十字星_详细_{timestamp}.txt')
        try:
            with open(txt_path, 'w', encoding='utf-8') as f:
                f.write("涨停后回调+十字星筛选结果详细数据\n")
                f.write(f"生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n")
                for r in results:
                    f.write(f"股票: {r['股票代码']} {r['股票名称']}\n")
                    f.write(f"分析日期: {r['分析日期']}\n")
                    f.write(f"涨停日期: {r['涨停日期']}  开盘: {r['涨停开盘']}  收盘: {r['涨停收盘']}  换手率: {r['涨停换手率(%)']}%\n")
                    f.write(f"实体中点: {r['实体中点']}  当前收盘价: {r['当前收盘价']}  低于中点: {r['当前低于中点']}\n")
                    f.write(f"十字星出现日期: {r['十字星出现日期']}  开盘: {r['十字星开盘']}  收盘: {r['十字星收盘']}  开收比: {r['十字星开收比']}\n")
                    f.write("-" * 40 + "\n\n")
            print(f"📝 详细序列已保存: {txt_path}")
        except Exception as e:
            print(f"❌ 保存详细序列失败: {e}")

    # -------------------- 主运行函数 --------------------
    def run_zt_analysis(self, csv_path: str, end_date: str = None,
                        code_column: str = 'code', output_dir: str = 'output'):
        """运行涨停后回调+十字星分析"""
        if end_date is None:
            end_date = datetime.now().strftime('%Y-%m-%d')

        print("=" * 80)
        print("📈 涨停后回调+十字星筛选系统")
        print("=" * 80)
        print(f"输入文件: {csv_path}")
        print(f"分析日期: {end_date}")
        print(f"输出目录: {output_dir}")
        print(f"参数: 涨停涨幅≥{self.zt_pct_threshold}%, 换手率[{self.turn_min}%~{self.turn_max}%], 十字星阈值{self.star_ratio_threshold}")
        print("=" * 80)

        if not self.login():
            return

        try:
            stock_codes = self.read_stock_codes_from_csv(csv_path, code_column)
            if not stock_codes:
                print("❌ 未读取到股票代码")
                return

            results = self.batch_analyze_zt(stock_codes, end_date)
            if not results:
                print("❌ 没有满足条件的股票")
                return

            os.makedirs(output_dir, exist_ok=True)
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            self.save_zt_results(results, output_dir, timestamp)

            print("\n" + "=" * 80)
            print("🎉 分析任务完成!")
            print("=" * 80)

        except KeyboardInterrupt:
            print("\n⚠️  用户中断分析")
        except Exception as e:
            print(f"\n❌ 分析过程中出错: {e}")
            traceback.print_exc()
        finally:
            self.logout()


# -------------------- 辅助函数：创建示例CSV --------------------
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


# -------------------- 主菜单 --------------------
def main():
    print("=" * 80)
    print("📈 涨停后回调+十字星筛选系统")
    print("=" * 80)
    print("功能说明:")
    print("1. 从CSV文件读取股票代码")
    print("2. 筛选过去5天内出现涨停（非一字板）、换手率约5%、当前收盘价低于涨停实体中点、且涨停后出现过十字星的股票")
    print("3. 输出满足条件的股票列表及详细信息")
    print("=" * 80)

    # 创建分析器实例，可传入自定义参数
    analyzer = ZTPullbackAnalyzer(
        zt_pct_threshold=9.5,   # 涨停涨幅阈值，可调
        turn_min=4.0,            # 换手率下限
        turn_max=6.0,            # 换手率上限
        star_ratio_threshold=0.01 # 十字星判定阈值
    )

    while True:
        print("\n" + "=" * 80)
        print("请选择操作:")
        print("1. 运行批量筛选")
        print("2. 创建示例CSV文件")
        print("3. 测试单只股票")
        print("4. 查看输出目录")
        print("5. 修改参数（涨停涨幅、换手率范围、十字星阈值）")
        print("6. 退出")
        print("-" * 80)

        choice = input("请输入选择 (1-6): ").strip()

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

            analyzer.run_zt_analysis(
                csv_path=csv_path,
                end_date=end_date,
                code_column=code_column,
                output_dir=output_dir
            )

        elif choice == "2":
            create_sample_csv()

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
                result = analyzer.analyze_zt_pullback(code, end_date)
                if result:
                    print("\n" + "=" * 60)
                    print(f"✅ 满足条件: {result['股票代码']} {result['股票名称']}")
                    print("=" * 60)
                    for k, v in result.items():
                        print(f"{k}: {v}")
                else:
                    print(f"❌ {code} 不满足条件")
            finally:
                analyzer.logout()

        elif choice == "4":
            output_dir = 'output'
            if os.path.exists(output_dir):
                files = os.listdir(output_dir)
                if files:
                    print(f"\n输出目录内容 ({output_dir}/):")
                    csv_files = [f for f in files if f.endswith('.csv')]
                    txt_files = [f for f in files if f.endswith('.txt')]

                    if csv_files:
                        print("\n📊 CSV文件:")
                        for file in sorted(csv_files, reverse=True)[:5]:
                            file_path = os.path.join(output_dir, file)
                            size = os.path.getsize(file_path) / 1024
                            mtime = datetime.fromtimestamp(os.path.getmtime(file_path))
                            print(f"  {file} ({size:.1f}KB, {mtime:%m-%d %H:%M})")

                    if txt_files:
                        print("\n📝 文本文件:")
                        for file in sorted(txt_files, reverse=True)[:3]:
                            file_path = os.path.join(output_dir, file)
                            size = os.path.getsize(file_path) / 1024
                            print(f"  {file} ({size:.1f}KB)")
                else:
                    print("目录为空")
            else:
                print("输出目录不存在")

        elif choice == "5":
            print("\n当前参数设置：")
            print(f"  涨停涨幅阈值: {analyzer.zt_pct_threshold}%")
            print(f"  换手率范围: {analyzer.turn_min}% ~ {analyzer.turn_max}%")
            print(f"  十字星判定阈值: {analyzer.star_ratio_threshold}")
            print("-" * 40)
            try:
                new_zt = input("请输入新的涨停涨幅阈值（例如9.5，回车不修改）: ").strip()
                if new_zt:
                    analyzer.zt_pct_threshold = float(new_zt)
                new_turn_min = input("请输入新的换手率下限（例如4，回车不修改）: ").strip()
                if new_turn_min:
                    analyzer.turn_min = float(new_turn_min)
                new_turn_max = input("请输入新的换手率上限（例如6，回车不修改）: ").strip()
                if new_turn_max:
                    analyzer.turn_max = float(new_turn_max)
                new_star = input("请输入新的十字星阈值（例如0.01，回车不修改）: ").strip()
                if new_star:
                    analyzer.star_ratio_threshold = float(new_star)
                print("✅ 参数已更新")
            except ValueError:
                print("❌ 输入格式错误，参数未修改")

        elif choice == "6":
            print("👋 谢谢使用，再见！")
            break

        else:
            print("❌ 无效选择，请重新输入")


if __name__ == "__main__":
    os.makedirs('output', exist_ok=True)
    main()