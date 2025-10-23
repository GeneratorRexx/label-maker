
import os
import logging
import re
from typing import Dict, Any
from io import BytesIO
from dotenv import load_dotenv

load_dotenv()

from telegram import Update, ReplyKeyboardMarkup, ReplyKeyboardRemove
from telegram.ext import (
    Application, 
    CommandHandler, 
    MessageHandler, 
    filters, 
    ContextTypes,
    ConversationHandler
)

from reportlab.lib.pagesizes import A4, landscape
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch, cm
from reportlab.lib import colors
from reportlab.pdfgen import canvas
from reportlab.lib.enums import TA_LEFT, TA_CENTER

logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

(CONSIGNEE_NAME, EXPORTER_NAME, INVOICE_NUMBER, PACKET_RANGE) = range(4)


class LabelGenerator:
    
    def __init__(self):
        self.styles = getSampleStyleSheet()
        self._setup_custom_styles()
    
    def _setup_custom_styles(self):
        self.title_style = ParagraphStyle(
            'CustomTitle',
            parent=self.styles['Normal'],
            fontSize=28,
            fontName='Helvetica-Bold',
            spaceAfter=15,
            leading=32
        )
        
        self.normal_style = ParagraphStyle(
            'CustomNormal',
            parent=self.styles['Normal'],
            fontSize=28,
            fontName='Helvetica',
            spaceAfter=12,
            leading=32
        )
        
        self.packet_style = ParagraphStyle(
            'PacketStyle',
            parent=self.styles['Normal'],
            fontSize=52,
            fontName='Helvetica-Bold',
            alignment=TA_CENTER,
            spaceAfter=20,
            leading=56
        )
    
    def generate_labels_pdf(self, data: Dict[str, Any]) -> BytesIO:
        buffer = BytesIO()
        
        packet_info = self._parse_packet_range(data['packet_range'])
        start_packet = packet_info['start']
        end_packet = packet_info['end']
        total_packets = packet_info['total']
        
        doc = SimpleDocTemplate(
            buffer,
            pagesize=landscape(A4),
            rightMargin=1*cm,
            leftMargin=1*cm,
            topMargin=1*cm,
            bottomMargin=1*cm
        )
        
        story = []
        
        for packet_num in range(start_packet, end_packet + 1):
            story.extend(self._create_single_label(data, packet_num, total_packets))
            
            if packet_num < end_packet:
                from reportlab.platypus import PageBreak
                story.append(PageBreak())
        
        doc.build(story)
        buffer.seek(0)
        return buffer
    
    def _parse_packet_range(self, packet_range: str) -> Dict[str, int]:
        try:
            if '/' in packet_range:
                range_part, total_part = packet_range.split('/')
                total = int(total_part.strip())
                
                if '-' in range_part:
                    start_str, end_str = range_part.split('-')
                    start = int(start_str.strip())
                    end = int(end_str.strip())
                else:
                    start = end = int(range_part.strip())
                
                return {'start': start, 'end': end, 'total': total}
            else:
                raise ValueError("Invalid format")
        except (ValueError, IndexError):
            raise ValueError(
                "Invalid packet range format. Use format like '1-25/180' for range "
                "or '152/188' for single packet."
            )
    
    def _create_single_label(self, data: Dict[str, Any], packet_num: int, total: int):
        elements = []
        
        elements.append(Spacer(1, 0.2*cm))
        
        label_data = [
            [Paragraph('<b>Consignee</b>', self.title_style)],
            [Paragraph(f"{data['consignee_name']}", self.normal_style)],
            [Spacer(1, 0.4*cm)],
            
            [Paragraph('<b>Exporter</b>', self.title_style)],
            [Paragraph(f"{data['exporter_name']}", self.normal_style)],
            [Spacer(1, 0.4*cm)],
            
            [Paragraph(f"<b>INV. {data['invoice_number']}</b>", self.title_style)],
            [Spacer(1, 0.8*cm)],
            
            [Paragraph(f"<b>Pkt No. {packet_num}/{total}</b>", self.packet_style)],
        ]
        
        table = Table(label_data, colWidths=[27*cm])
        table.setStyle(TableStyle([
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('LEFTPADDING', (0, 0), (-1, -1), 0.8*cm),
            ('RIGHTPADDING', (0, 0), (-1, -1), 0.8*cm),
            ('TOPPADDING', (0, 0), (-1, -1), 0.2*cm),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 0.2*cm),
            ('BOX', (0, 0), (-1, -1), 3, colors.black),
            ('LINEBELOW', (0, 2), (-1, 2), 2, colors.lightgrey),
            ('LINEBELOW', (0, 5), (-1, 5), 2, colors.lightgrey),
        ]))
        
        elements.append(table)
        
        return elements


class ShippingLabelBot:
    
    def __init__(self):
        self.label_generator = LabelGenerator()
    
    async def start(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        user = update.effective_user
        await update.message.reply_text(
            f"Hi {user.first_name}!\n\n"
            "I'll help you generate shipping labels. Let's collect the information step by step.\n\n"
            "First, please provide the <b>Consignee Name</b>:",
            parse_mode='HTML'
        )
        return CONSIGNEE_NAME
    
    async def consignee_name(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        context.user_data['consignee_name'] = update.message.text.strip()
        await update.message.reply_text(
            "Great! Now please provide the <b>Exporter Name</b>:",
            parse_mode='HTML'
        )
        return EXPORTER_NAME
    
    async def exporter_name(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        context.user_data['exporter_name'] = update.message.text.strip()
        await update.message.reply_text(
            "Perfect! Now please provide the <b>Invoice Number</b>:\n\n",
            parse_mode='HTML'
        )
        return INVOICE_NUMBER
    
    async def invoice_number(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        context.user_data['invoice_number'] = update.message.text.strip()
        await update.message.reply_text(
            "Perfect! Finally, please provide the <b>Packet Range</b>:\n\n"
            "Format options:\n"
            "For range: <code>1-25/180</code> (packets 1 to 25 out of 180 total)\n"
            "For single: <code>152/188</code> (packet 152 out of 188 total)\n\n"
            "Please enter your packet range:",
            parse_mode='HTML'
        )
        return PACKET_RANGE
    
    async def packet_range(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        packet_range_input = update.message.text.strip()
        
        try:
            self.label_generator._parse_packet_range(packet_range_input)
            context.user_data['packet_range'] = packet_range_input
            
            await update.message.reply_text(
                "Processing your request...\n"
                "Generating shipping labels PDF...",
                parse_mode='HTML'
            )
            
            pdf_buffer = await self._generate_pdf(context.user_data)
            
            filename = f"labels_{context.user_data['invoice_number'].replace('/', '_')}.pdf"
            await update.message.reply_document(
                document=pdf_buffer,
                filename=filename,
                caption=f"Your shipping labels are ready!\n\n"
                       f"Summary:\n"
                       f"Consignee: {context.user_data['consignee_name']}\n"
                       f"Exporter: {context.user_data['exporter_name']}\n"
                       f"Invoice: {context.user_data['invoice_number']}\n"
                       f"Packets: {context.user_data['packet_range']}\n\n"
                       f"Use /start to generate more labels.",
                parse_mode='HTML'
            )
            
            context.user_data.clear()
            return ConversationHandler.END
            
        except ValueError as e:
            await update.message.reply_text(
                f"<b>Invalid packet range format!</b>\n\n"
                f"Error: {str(e)}\n\n"
                f"Please try again with the correct format:\n"
                f"For range: <code>1-25/180</code>\n"
                f"For single: <code>152/188</code>",
                parse_mode='HTML'
            )
            return PACKET_RANGE
        except Exception as e:
            logger.error(f"Error generating PDF: {e}")
            await update.message.reply_text(
                "An error occurred while generating the PDF. "
                "Please try again or contact support."
            )
            return ConversationHandler.END
    
    async def _generate_pdf(self, data: Dict[str, Any]) -> BytesIO:
        return self.label_generator.generate_labels_pdf(data)
    
    async def cancel(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
        await update.message.reply_text(
            "Operation cancelled. Use /start to begin again.",
            reply_markup=ReplyKeyboardRemove()
        )
        context.user_data.clear()
        return ConversationHandler.END
    
    async def error_handler(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        logger.error(f"Exception while handling an update: {context.error}")
        
        if update and update.message:
            await update.message.reply_text(
                "An unexpected error occurred. Please try again with /start."
            )


def main():
    bot_token = os.getenv('BOT_TOKEN')
    
    if not bot_token:
        print("Error: BOT_TOKEN environment variable not set!")
        print("\nTo set up your bot:")
        print("1. Create a bot with @BotFather on Telegram")
        print("2. Get your bot token")
        print("3. Set environment variable:")
        print("   Windows: set BOT_TOKEN=your_bot_token_here")
        print("   Linux/Mac: export BOT_TOKEN=your_bot_token_here")
        print("4. Run this script again")
        return
    
    bot = ShippingLabelBot()
    
    application = Application.builder().token(bot_token).build()
    
    conv_handler = ConversationHandler(
        entry_points=[CommandHandler('start', bot.start)],
        states={
            CONSIGNEE_NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, bot.consignee_name)],
            EXPORTER_NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, bot.exporter_name)],
            INVOICE_NUMBER: [MessageHandler(filters.TEXT & ~filters.COMMAND, bot.invoice_number)],
            PACKET_RANGE: [MessageHandler(filters.TEXT & ~filters.COMMAND, bot.packet_range)],
        },
        fallbacks=[CommandHandler('cancel', bot.cancel)],
        allow_reentry=True
    )
    
    application.add_handler(conv_handler)
    application.add_error_handler(bot.error_handler)
    
    print("Starting Shipping Label Bot...")
    print("Bot is running! Press Ctrl+C to stop.")
    
    try:
        application.run_polling(allowed_updates=Update.ALL_TYPES)
    except KeyboardInterrupt:
        print("\nBot stopped by user.")
    except Exception as e:
        print(f"Error running bot: {e}")


if __name__ == '__main__':
    main()
