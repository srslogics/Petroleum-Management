"use strict";

// Each line is English | Hindi | Marathi. Form values and saved records stay unchanged.
const managerPhrases = `
Add credit sale|उधार बिक्री जोड़ें|उधारीची विक्री जोडा
Credit sale|उधार बिक्री|उधारीची विक्री
Customer name|ग्राहक का नाम|ग्राहकाचे नाव
Credit amount (₹)|उधार राशि (₹)|उधारीची रक्कम (₹)
Sale reference (optional)|बिक्री का संदर्भ (वैकल्पिक)|विक्रीचा संदर्भ (ऐच्छिक)
Credit|उधार|उधारी
Enter any cash expenses, then count the cash in your till.|खर्च दर्ज करें, फिर नकद गिनें।|खर्च नोंदवा, मग रोख मोजा.
Count the cash in your till.|कैश बॉक्स में नकद गिनें।|कॅश बॉक्समधील रोख मोजा.
Cancel shift|शिफ्ट रद्द करें|शिफ्ट रद्द करा
Only cancel an unused shift. The nozzles will be released and the owner will see your reason.|सिर्फ बिना काम वाली शिफ्ट रद्द करें। नोज़ल फिर से उपलब्ध होंगे और मालिक को कारण दिखेगा।|फक्त काम सुरू न केलेली शिफ्ट रद्द करा. नोजल पुन्हा उपलब्ध होतील आणि मालकाला कारण दिसेल.
The owner will see these draft entries. They will be excluded from sales and payments.|मालिक को ये एंट्री दिखेंगी। इन्हें बिक्री और भुगतान में नहीं गिना जाएगा।|मालकाला या नोंदी दिसतील. त्या विक्री आणि देयकांमध्ये मोजल्या जाणार नाहीत.
I entered these details by mistake. No fuel was sold and no payments were taken.|मैंने ये जानकारी गलती से भरी थी। कोई ईंधन नहीं बेचा और कोई भुगतान नहीं लिया।|मी ही माहिती चुकून भरली. इंधन विकले नाही आणि पैसे घेतले नाहीत.
This till has saved activity. Review it with the owner before cancelling.|कैश बॉक्स में एंट्री है। रद्द करने से पहले मालिक के साथ जाँचें।|कॅश बॉक्समध्ये नोंदी आहेत. रद्द करण्यापूर्वी मालकासोबत तपासा.
Ask the owner to review pending credit before cancelling this shift.|शिफ्ट रद्द करने से पहले मालिक से उधार की एंट्री जाँचने को कहें।|शिफ्ट रद्द करण्यापूर्वी मालकाला उधारीच्या नोंदी तपासायला सांगा.
This shift has imported records. Review them with the owner.|इस शिफ्ट में इम्पोर्ट की गई एंट्री हैं। मालिक के साथ जाँचें।|या शिफ्टमध्ये आयात केलेल्या नोंदी आहेत. मालकासोबत तपासा.
Reason for cancellation|रद्द करने का कारण|रद्द करण्याचे कारण
Keep shift|शिफ्ट जारी रखें|शिफ्ट सुरू ठेवा
Confirm cancellation|रद्द करने की पुष्टि करें|रद्द करण्याची पुष्टी करा
Shift cancelled. The nozzles are available again.|शिफ्ट रद्द हुई। नोज़ल फिर उपलब्ध हैं।|शिफ्ट रद्द झाली. नोजल पुन्हा उपलब्ध आहेत.
This shift was cancelled.|यह शिफ्ट रद्द हो गई है।|ही शिफ्ट रद्द झाली आहे.
Enter a reason for cancelling the shift.|शिफ्ट रद्द करने का कारण लिखें।|शिफ्ट रद्द करण्याचे कारण लिहा.
Resume the shift to check unsaved entries first.|पहले शिफ्ट फिर खोलकर बिना सेव की गई जानकारी जाँचें।|आधी शिफ्ट पुन्हा उघडून जतन न केलेल्या नोंदी तपासा.
This shift has recorded activity. Review the entries or contact the owner.|इस शिफ्ट में काम दर्ज है। जानकारी जाँचें या मालिक से बात करें।|या शिफ्टमध्ये काम नोंदवले आहे. नोंदी तपासा किंवा मालकाशी संपर्क करा.
The entries changed. Refresh the shift and check again.|जानकारी बदल गई है। शिफ्ट फिर खोलकर जाँचें।|नोंदी बदलल्या आहेत. शिफ्ट पुन्हा उघडून तपासा.
Review and submit|जाँचें और जमा करें|तपासा आणि जमा करा
Submit shift|शिफ्ट जमा करें|शिफ्ट जमा करा
Shift sent to the owner for review.|शिफ्ट जाँच के लिए मालिक को भेज दी गई है।|शिफ्ट तपासणीसाठी मालकाकडे पाठवली आहे.
Cash entries changed. Reload the shift before submitting.|नकदी की जानकारी बदल गई है। जमा करने से पहले शिफ्ट फिर से खोलें।|रोख रक्कम बदलली आहे. जमा करण्यापूर्वी शिफ्ट पुन्हा उघडा.
Language|भाषा|भाषा
Station Manager App|स्टेशन मैनेजर ऐप|स्टेशन मॅनेजर ॲप
Daily operations|रोज़ का काम|रोजचे काम
Station operations|स्टेशन का काम|स्टेशनचे काम
History|इतिहास|इतिहास
Requests|अनुरोध|विनंत्या
Security|सुरक्षा|सुरक्षा
My shift|मेरी शिफ्ट|माझी शिफ्ट
Owner requests|मालिक के सवाल|मालकाचे प्रश्न
Past shifts|पुरानी शिफ्टें|मागील शिफ्ट
Bills|बिल|बिले
Send a bill to the owner|मालिक को बिल भेजें|मालकाला बिल पाठवा
Choose a bill|बिल चुनें|बिल निवडा
Choose a PDF or a photo, up to 4 MB.|4 MB तक की PDF या फोटो चुनें।|4 MB पर्यंतची PDF किंवा फोटो निवडा.
Send bill|बिल भेजें|बिल पाठवा
Bills you sent|आपके भेजे हुए बिल|तुम्ही पाठवलेली बिले
View bill|बिल देखें|बिल पाहा
Loading bills…|बिल खुल रहे हैं…|बिले उघडत आहेत…
Show older bills|पुराने बिल देखें|जुनी बिले पाहा
You haven’t sent any bills yet.|आपने अभी कोई बिल नहीं भेजा है।|तुम्ही अजून कोणतेही बिल पाठवलेले नाही.
You already sent this bill.|आप यह बिल पहले ही भेज चुके हैं।|तुम्ही हे बिल आधीच पाठवले आहे.
Bill sent to the owner.|बिल मालिक को भेज दिया गया है।|बिल मालकाला पाठवले आहे.
Choose a bill to upload.|अपलोड करने के लिए बिल चुनें।|अपलोड करण्यासाठी बिल निवडा.
Choose a bill that is 4 MB or smaller.|4 MB या उससे छोटा बिल चुनें।|4 MB किंवा त्यापेक्षा लहान बिल निवडा.
Choose a PDF, JPG, PNG or WebP bill.|PDF, JPG, PNG या WebP बिल चुनें।|PDF, JPG, PNG किंवा WebP बिल निवडा.
Could not read this bill. Choose the file again.|बिल पढ़ा नहीं जा सका। फ़ाइल फिर चुनें।|बिल वाचता आले नाही. फाइल पुन्हा निवडा.
Could not load bills. Tap Refresh to try again.|बिल नहीं खुल पाए। फिर कोशिश करने के लिए रीफ़्रेश दबाएँ।|बिले उघडता आली नाहीत. पुन्हा प्रयत्न करण्यासाठी रिफ्रेश दाबा.
Testing fuel|जाँच का ईंधन|चाचणीचे इंधन
Testing petrol (L)|जाँच में लगा पेट्रोल (लीटर)|चाचणीसाठी वापरलेले पेट्रोल (लिटर)
Testing diesel (L)|जाँच में लगा डीज़ल (लीटर)|चाचणीसाठी वापरलेले डिझेल (लिटर)
Testing fuel cannot exceed the meter litres.|जाँच के लिए ईंधन मीटर पर दर्ज लीटर से अधिक नहीं हो सकता।|चाचणीसाठी वापरलेले इंधन मीटरवर नोंदलेल्या लिटरपेक्षा जास्त असू शकत नाही.
Enter the total litres used for testing during this shift. Leave blank if none.|इस शिफ्ट में जाँच के लिए इस्तेमाल हुए कुल लीटर भरें। अगर जाँच नहीं हुई, तो खाली छोड़ें।|या शिफ्टमध्ये चाचणीसाठी वापरलेले एकूण लिटर भरा. चाचणी झाली नसेल तर रिकामे सोडा.
Daily opening stock|दिन की शुरुआत का स्टॉक|दिवसाच्या सुरुवातीचा साठा
Loading opening stock…|शुरुआत का स्टॉक खुल रहा है…|सुरुवातीचा साठा उघडत आहे…
Not entered yet|अभी नहीं भरा गया|अजून भरलेला नाही
Opening stock has not been entered.|शुरुआत का स्टॉक अभी नहीं भरा गया है।|सुरुवातीचा साठा अजून भरलेला नाही.
Opening stock is locked.|शुरुआत का स्टॉक लॉक है।|सुरुवातीचा साठा लॉक आहे.
Enter opening stock|शुरुआत का स्टॉक भरें|सुरुवातीचा साठा भरा
Edit opening stock|शुरुआत का स्टॉक बदलें|सुरुवातीचा साठा बदला
Reload opening stock|शुरुआत का स्टॉक फिर देखें|सुरुवातीचा साठा पुन्हा पाहा
Enter the litres in the tanks at the start of the day. This stock is shared by all shifts.|दिन की शुरुआत में टंकी में जितने लीटर हैं, उतने भरें। यह सभी शिफ्टों के लिए है।|दिवसाच्या सुरुवातीला टाक्यांमध्ये असलेले लिटर भरा. हा साठा सर्व शिफ्टसाठी आहे.
Petrol opening stock (L)|शुरुआत का पेट्रोल (लीटर)|सुरुवातीचा पेट्रोल साठा (लिटर)
Diesel opening stock (L)|शुरुआत का डीज़ल (लीटर)|सुरुवातीचा डिझेल साठा (लिटर)
Save daily opening stock|दिन का शुरुआत का स्टॉक सेव करें|दिवसाचा सुरुवातीचा साठा जतन करा
Daily opening stock saved.|दिन का शुरुआत का स्टॉक सेव हो गया।|दिवसाचा सुरुवातीचा साठा जतन झाला.
Someone changed the opening stock. Reopen it to see the latest numbers.|स्टॉक बदल गया है। नए नंबर देखने के लिए इसे फिर खोलें।|साठा बदलला आहे. नवीन नंबर पाहण्यासाठी तो पुन्हा उघडा.
You can enter opening stock for today or for your open shift.|आज का या अपनी चालू शिफ्ट का शुरुआती स्टॉक भर सकते हैं।|आजचा किंवा तुमच्या चालू शिफ्टचा सुरुवातीचा साठा भरू शकता.
Completed|पूरी हुई|पूर्ण झाली
Cancelled|रद्द हुई|रद्द केली
Add entries|प्रविष्टियाँ जोड़ें|नोंदी जोडा
Choose a date to add or edit shift entries.|शिफ्ट की प्रविष्टियाँ जोड़ने या बदलने के लिए तारीख चुनें।|शिफ्टच्या नोंदी जोडण्यासाठी किंवा बदलण्यासाठी तारीख निवडा.
Finish or cancel your open shift in My shift first.|पहले मेरी शिफ्ट में खुली शिफ्ट पूरी या रद्द करें।|आधी माझी शिफ्टमध्ये सुरू असलेली शिफ्ट पूर्ण किंवा रद्द करा.
No rates saved for this date. Check the current rates above before continuing.|इस तारीख के दर उपलब्ध नहीं हैं। आगे बढ़ने से पहले ऊपर के मौजूदा दर जाँचें।|या तारखेचे दर उपलब्ध नाहीत. पुढे जाण्यापूर्वी वरील सध्याचे दर तपासा.
Not started|शुरू नहीं हुई|सुरू झालेली नाही
Check your shifts by date and edit completed entries.|तारीख चुनकर अपनी शिफ्ट देखें और पूरी हुई शिफ्ट की एंट्री बदलें।|तारीख निवडून तुमच्या शिफ्ट पाहा आणि पूर्ण झालेल्या शिफ्टच्या नोंदी बदला.
Pick the date of the shift you want to edit.|जिस शिफ्ट की जानकारी बदलनी है उसकी तारीख चुनें।|ज्या शिफ्टची माहिती बदलायची आहे ती तारीख निवडा.
Previous day|पिछला दिन|मागील दिवस
Next day|अगला दिन|पुढील दिवस
Shift date|शिफ्ट की तारीख|शिफ्टची तारीख
Show shifts|शिफ्ट देखें|शिफ्ट पाहा
Edit entries|जानकारी बदलें|माहिती बदला
No finished shifts for this date.|इस तारीख की कोई पूरी हुई शिफ्ट नहीं है।|या तारखेला पूर्ण झालेली शिफ्ट नाही.
Edit past entries|पुरानी जानकारी बदलें|जुनी माहिती बदला
Choose the entry you want to change.|जो बदलना है उसे चुनें।|जे बदलायचे आहे ते निवडा.
Entry to edit|क्या बदलना है|काय बदलायचे आहे
Choose an entry|एक चीज़ चुनें|एक गोष्ट निवडा
Edits you sent|आपके भेजे हुए बदलाव|तुम्ही पाठवलेले बदल
Waiting for owner|मालिक की जाँच बाकी है|मालकाची तपासणी बाकी आहे
Reviewed|जाँच हुई|तपासले
Change an entry|जानकारी बदलें|माहिती बदला
Saved value|पहले की जानकारी|आधीची माहिती
Correct number (L)|सही नंबर (लीटर)|बरोबर नंबर (लिटर)
Correct number (₹)|सही रकम (₹)|बरोबर रक्कम (₹)
Correct details|सही जानकारी|बरोबर माहिती
Why are you changing it?|आप इसे क्यों बदल रहे हैं?|तुम्ही हे का बदलत आहात?
The owner will see your edit. The shift report stays as it was until the owner makes a correction.|मालिक आपका बदलाव देखेंगे। रिपोर्ट में बदलाव मालिक करेंगे।|मालक तुमचा बदल पाहतील. अहवालात बदल मालक करतील.
Send edit to owner|बदल मालिक को भेजें|बदल मालकाला पाठवा
Edit sent to the owner.|बदल मालिक को भेज दिया।|बदल मालकाला पाठवला.
Entry|जानकारी|माहिती
Before|पहले|आधी
After|बाद में|नंतर
Reason|कारण|कारण
Other entry details|बाकी जानकारी|इतर माहिती
Cash counted|गिने हुए नकद पैसे|मोजलेली रोख रक्कम
UPI collected|UPI से मिले पैसे|UPI ने मिळालेले पैसे
Card collected|कार्ड से मिले पैसे|कार्डने मिळालेले पैसे
Petrol delivered|आया हुआ पेट्रोल|आलेले पेट्रोल
Diesel delivered|आया हुआ डीज़ल|आलेले डिझेल
Petrol left in tank|टंकी में बचा पेट्रोल|टाकीत उरलेले पेट्रोल
Diesel left in tank|टंकी में बचा डीज़ल|टाकीत उरलेले डिझेल
Enter a different value.|पहले से अलग जानकारी भरें।|आधीपेक्षा वेगळी माहिती भरा.
This entry changed. Go back and open it again.|यह जानकारी बदल गई है। वापस जाकर इसे फिर खोलें।|ही माहिती बदलली आहे. मागे जाऊन ती पुन्हा उघडा.
Account security|खाते की सुरक्षा|खात्याची सुरक्षा
Sign in|लॉग इन करें|लॉग इन करा
Sign out|लॉग आउट करें|लॉग आउट करा
Owner sign-in|मालिक का लॉग इन|मालकाचे लॉग इन
Use the mobile number and password your owner gave you.|मालिक ने जो मोबाइल नंबर और पासवर्ड दिया है, उसे डालें।|मालकाने दिलेला मोबाइल नंबर आणि पासवर्ड टाका.
Enter your account details to continue.|आगे जाने के लिए अपनी जानकारी डालें।|पुढे जाण्यासाठी तुमची माहिती टाका.
Record readings, collections and deliveries.|मीटर की रीडिंग, पैसे और टैंकर की जानकारी भरें।|मीटर रीडिंग, पैसे आणि टँकरची माहिती भरा.
Mobile number or email|मोबाइल नंबर या ईमेल|मोबाइल नंबर किंवा ईमेल
Password|पासवर्ड|पासवर्ड
Show password|पासवर्ड दिखाएँ|पासवर्ड दाखवा
Hide password|पासवर्ड छिपाएँ|पासवर्ड लपवा
Authenticator or recovery code|ऐप का कोड या बैकअप कोड|ॲपमधला कोड किंवा बॅकअप कोड
Verify and sign in|कोड जाँचकर लॉग इन करें|कोड तपासून लॉग इन करा
Verify your sign-in|लॉग इन का कोड डालें|लॉग इनचा कोड टाका
Enter the six-digit code from your authenticator app, or use a recovery code.|ऐप का 6 अंकों का कोड या बैकअप कोड डालें।|ॲपमधला 6 अंकी कोड किंवा बॅकअप कोड टाका.
Back to sign in|लॉग इन पर वापस जाएँ|लॉग इनवर परत जा
Fill demo sign-in|डेमो की जानकारी भरें|डेमोची माहिती भरा
Install app|ऐप इंस्टॉल करें|ॲप इन्स्टॉल करा
Your station, one tap away|स्टेशन का ऐप होम स्क्रीन पर रखें|स्टेशनचे ॲप होम स्क्रीनवर ठेवा
Done|हो गया|झाले
Skip to main content|मुख्य हिस्से पर जाएँ|मुख्य भागावर जा
Notifications|सूचनाएँ|सूचना
Check what needs maintenance or is due to expire.|देखें किसकी सर्विस करनी है या किसकी तारीख खत्म होने वाली है।|कशाची सर्व्हिस करायची आहे किंवा कशाची मुदत संपत आहे ते पाहा.
Checking reminders…|सूचनाएँ देख रहे हैं…|सूचना तपासत आहोत…
Nothing is due right now.|अभी कुछ बाकी नहीं है।|सध्या काही बाकी नाही.
Station item reminders|स्टेशन की याद दिलाने वाली सूचनाएँ|स्टेशनच्या आठवणी
Maintenance due|सर्विस की तारीख|सर्व्हिसची तारीख
Expiry|समाप्ति की तारीख|मुदत संपण्याची तारीख
Maintenance|सर्विस|सर्व्हिस
Overdue|तारीख निकल गई|तारीख उलटली
Due soon|तारीख पास है|तारीख जवळ आली आहे
Open a shift|शिफ्ट शुरू करें|शिफ्ट सुरू करा
Open shift|शिफ्ट शुरू करें|शिफ्ट सुरू करा
Join open shift|चल रही शिफ्ट में जुड़ें|चालू शिफ्टमध्ये सामील व्हा
Tap Open shift to start your till. If someone has already started the shift, tap Join open shift.|अपना कैश बॉक्स शुरू करने के लिए शिफ्ट शुरू करें दबाएँ। शिफ्ट पहले से चल रही है तो उसमें जुड़ें।|तुमचा कॅश बॉक्स सुरू करण्यासाठी शिफ्ट सुरू करा दाबा. शिफ्ट आधीच चालू असेल तर त्यात सामील व्हा.
Opening readings|शुरू की मीटर रीडिंग|सुरुवातीची मीटर रीडिंग
Enter the meter reading for each nozzle you’ll use, before you sell fuel from it. You can add more readings after opening the shift.|जिस नोज़ल से तेल देना है, पहले उसकी रीडिंग भरें। बाकी रीडिंग बाद में भी भर सकते हैं।|ज्या नोझलमधून इंधन द्यायचे आहे, त्याचे रीडिंग आधी भरा. बाकी रीडिंग नंतरही भरू शकता.
Check the readings shown, then tap Open shift.|रीडिंग देखें, फिर शिफ्ट शुरू करें दबाएँ।|रीडिंग तपासा, मग शिफ्ट सुरू करा दाबा.
Opening reading (L)|शुरू की रीडिंग (लीटर)|सुरुवातीचे रीडिंग (लिटर)
Enter meter reading|मीटर रीडिंग डालें|मीटर रीडिंग टाका
Needs a reading|रीडिंग भरनी है|रीडिंग भरायचे आहे
Carried forward|पिछली शिफ्ट की आखिरी रीडिंग|मागील शिफ्टचे शेवटचे रीडिंग
Set by owner|मालिक ने भरा|मालकाने भरले
Save readings|रीडिंग सेव करें|रीडिंग जतन करा
Refresh readings|नई रीडिंग देखें|नवीन रीडिंग पाहा
Selling rates|ईंधन की कीमत|इंधनाचा दर
Petrol|पेट्रोल|पेट्रोल
Diesel|डीज़ल|डिझेल
Not set|अभी तय नहीं है|अजून ठरले नाही
Waiting for fuel rates|ईंधन की कीमत भरनी है|इंधनाचा दर भरायचा आहे
Ask the owner to set the selling rates in Station settings before you open the shift.|मालिक से कहें कि शिफ्ट शुरू करने से पहले ईंधन की कीमत भरें।|शिफ्ट सुरू करण्याआधी मालकाला इंधनाचा दर भरायला सांगा.
Opening cash in your till (₹)|शुरू में कैश बॉक्स में पैसे (₹)|सुरुवातीला कॅश बॉक्समधील पैसे (₹)
Count the cash already in your till. Enter 0 if it is empty.|कैश बॉक्स में रखे पैसे गिनकर भरें। खाली है तो 0 डालें।|कॅश बॉक्समधले पैसे मोजून भरा. रिकामा असेल तर 0 टाका.
There is no open shift yet. Tap Open shift if you’re starting now.|अभी कोई शिफ्ट नहीं चल रही। काम शुरू कर रहे हैं तो शिफ्ट शुरू करें दबाएँ।|सध्या शिफ्ट चालू नाही. काम सुरू करत असाल तर शिफ्ट सुरू करा दाबा.
Readings saved for everyone on this shift.|रीडिंग सेव हो गई। इस शिफ्ट के सभी मैनेजर इसे देख सकते हैं।|रीडिंग जतन झाले. या शिफ्टमधील सर्व मॅनेजर ते पाहू शकतात.
Latest opening readings loaded.|नई रीडिंग दिख रही हैं।|नवीन रीडिंग दिसत आहेत.
Shift entries|शिफ्ट की जानकारी|शिफ्टची माहिती
Enter cash in My till. Tap My nozzles to choose the meters you work on.|पैसों की जानकारी मेरे कैश बॉक्स में भरें। अपने मीटर चुनने के लिए मेरे नोज़ल दबाएँ।|पैशांची माहिती माझा कॅश बॉक्समध्ये भरा. तुमचे मीटर निवडण्यासाठी माझे नोझल दाबा.
Enter cash, UPI and card under Payments. Tap My nozzles to choose the meters you work on.|नकद, UPI और कार्ड की रकम भुगतान में भरें। अपने मीटर मेरे नोज़ल में चुनें।|रोख, UPI आणि कार्डची रक्कम पेमेंटमध्ये भरा. तुमचे मीटर माझे नोझलमध्ये निवडा.
Load readings or payments|फ़ाइल से रीडिंग या भुगतान जोड़ें|फाइलमधून रीडिंग किंवा पेमेंट जोडा
Read a receipt or delivery slip|रसीद या डिलीवरी पर्ची पढ़ें|पावती किंवा डिलिव्हरीची पर्ची वाचा
Save now|अभी सेव करें|आता जतन करा
Refresh shift|नई जानकारी देखें|नवीन माहिती पाहा
Loading your saved entries…|सेव की हुई जानकारी खुल रही है…|जतन केलेली माहिती उघडत आहे…
Nothing entered yet|अभी कुछ नहीं भरा है|अजून काही भरले नाही
Loading…|खुल रहा है…|उघडत आहे…
Working…|कृपया रुकें…|कृपया थांबा…
Saving…|सेव हो रहा है…|जतन होत आहे…
Saved|सेव हो गया|जतन झाले
Saved entries are up to date.|सेव की हुई जानकारी नई है।|जतन केलेली माहिती अद्ययावत आहे.
Unsaved changes|जानकारी अभी सेव नहीं हुई|माहिती अजून जतन झाली नाही
Saved only on this screen. Keep it open and tap Save now when your internet is back.|जानकारी सिर्फ इस स्क्रीन पर है। स्क्रीन खुली रखें। इंटरनेट आने पर अभी सेव करें दबाएँ।|माहिती फक्त या स्क्रीनवर आहे. स्क्रीन उघडी ठेवा. इंटरनेट आल्यावर आता जतन करा दाबा.
Someone else changed these entries. Note your numbers before loading the saved entries.|किसी और ने जानकारी बदली है। सेव की हुई जानकारी खोलने से पहले अपने नंबर लिख लें।|दुसऱ्या कोणीतरी माहिती बदलली आहे. जतन केलेली माहिती उघडण्याआधी तुमचे आकडे लिहून ठेवा.
Load saved entries|सेव की हुई जानकारी खोलें|जतन केलेली माहिती उघडा
Load saved entries?|सेव की हुई जानकारी खोलें?|जतन केलेली माहिती उघडायची?
Meters & stock|मीटर और टैंक|मीटर आणि टाक्या
Payments|भुगतान|पेमेंट
Payments received|मिले हुए पैसे|मिळालेले पैसे
UPI, card, HP Pay and DT Plus|UPI, कार्ड, HP Pay और DT Plus|UPI, कार्ड, HP Pay आणि DT Plus
Enter the totals for these payments.|इन भुगतानों की कुल रकम भरें।|या पेमेंटची एकूण रक्कम भरा.
Tanker delivery|टैंकर से आया ईंधन|टँकरमधून आलेले इंधन
Shift notes|शिफ्ट की बातें|शिफ्टची नोंद
Expenses|खर्च|खर्च
Meter readings|मीटर रीडिंग|मीटर रीडिंग
Choose your nozzles, then enter the meter reading before selling fuel and again when you finish.|अपने नोज़ल चुनें। ईंधन बेचने से पहले और काम खत्म होने पर मीटर रीडिंग भरें।|तुमचे नोझल निवडा. इंधन विकण्याआधी आणि काम संपल्यावर मीटर रीडिंग भरा.
My nozzles|मेरे नोज़ल|माझे नोझल
All nozzles shown|सभी नोज़ल दिख रहे हैं|सर्व नोझल दिसत आहेत
Choose the nozzles you’re working on for this shift.|इस शिफ्ट में जिन नोज़ल पर काम करेंगे, उन्हें चुनें।|या शिफ्टमध्ये ज्या नोझलवर काम करणार आहात, ते निवडा.
Choose My nozzles to show the meters you’re working on.|अपने मीटर देखने के लिए मेरे नोज़ल दबाएँ।|तुमचे मीटर पाहण्यासाठी माझे नोझल दाबा.
Save my nozzles|नोज़ल सेव करें|नोझल जतन करा
Add opening reading|शुरू की रीडिंग भरें|सुरुवातीचे रीडिंग भरा
Save opening reading|शुरू की रीडिंग सेव करें|सुरुवातीचे रीडिंग जतन करा
Enter the meter reading before selling fuel|ईंधन बेचने से पहले मीटर रीडिंग भरें|इंधन विकण्याआधी मीटर रीडिंग भरा
Read the meter now and enter the number before you sell fuel from this nozzle.|इस नोज़ल से तेल देने से पहले मीटर का नंबर भरें।|या नोझलमधून इंधन देण्याआधी मीटरचा आकडा भरा.
Stock and delivery details (optional)|स्टॉक और टैंकर की जानकारी (वैकल्पिक)|साठा आणि टँकरची माहिती (ऐच्छिक)
Fuel deliveries|टैंकर से आया ईंधन|टँकरमधून आलेले इंधन
Enter each delivery once for the station.|स्टेशन के लिए हर टैंकर की जानकारी एक बार भरें।|स्टेशनसाठी प्रत्येक टँकरची माहिती एकदाच भरा.
Fuel left in the tanks|टैंकों में बचा ईंधन|टाक्यांमध्ये उरलेले इंधन
(optional)|(ज़रूरी नहीं)|(ऐच्छिक)
Optional|ज़रूरी नहीं|ऐच्छिक
If you checked the tanks at the end of the shift, enter the litres you measured.|शिफ्ट के आखिर में टैंक नापा है तो लीटर भरें।|शिफ्टच्या शेवटी टाकी मोजली असेल तर लिटर भरा.
Enter the station’s UPI and card totals here. Enter each total once. Enter your cash in My till.|स्टेशन का कुल UPI और कार्ड भुगतान यहाँ एक बार भरें। नकद की जानकारी मेरे कैश बॉक्स में भरें।|स्टेशनचे एकूण UPI आणि कार्ड पेमेंट येथे एकदाच भरा. रोख रक्कम माझा कॅश बॉक्समध्ये भरा.
Enter the total paid by cash, UPI and card during this shift.|इस शिफ्ट में नकद, UPI और कार्ड से मिले पैसे भरें।|या शिफ्टमधील रोख, UPI आणि कार्डने मिळालेले पैसे भरा.
Payment references (optional)|भुगतान की रसीद या नंबर (ज़रूरी नहीं)|पेमेंटची पावती किंवा नंबर (ऐच्छिक)
You can enter the totals above or list the payments below. If you list payments, the app adds them up for you.|ऊपर कुल रकम भरें या नीचे अलग-अलग भुगतान भरें। नीचे भरेंगे तो ऐप रकम जोड़ देगा।|वर एकूण रक्कम भरा किंवा खाली वेगवेगळे पेमेंट भरा. खाली भरल्यास ॲप त्यांची बेरीज करेल.
Add UPI or card payments here.|UPI या कार्ड से मिले पैसे यहाँ भरें।|UPI किंवा कार्डने मिळालेले पैसे येथे भरा.
Add cash, UPI or card payments here.|नकद, UPI या कार्ड से मिले पैसे यहाँ भरें।|रोख, UPI किंवा कार्डने मिळालेले पैसे येथे भरा.
Did a tanker bring fuel?|क्या टैंकर से ईंधन आया?|टँकरमधून इंधन आले का?
If you received a tanker, enter the litres it delivered. Enter it once for the station. If no tanker came, leave this blank.|टैंकर आया तो कितने लीटर मिले, एक बार भरें। टैंकर नहीं आया तो खाली छोड़ें।|टँकर आला असेल तर किती लिटर मिळाले ते एकदाच भरा. टँकर आला नसेल तर रिकामे सोडा.
Leave blank if none|नहीं मिला तो खाली छोड़ें|मिळाले नसेल तर रिकामे सोडा
Add supplier or delivery slip details (optional)|सप्लायर या डिलीवरी पर्ची की जानकारी (ज़रूरी नहीं)|पुरवठादार किंवा डिलिव्हरीच्या पर्चीची माहिती (ऐच्छिक)
If you add delivery details here, the app adds the litres for you.|डिलीवरी की जानकारी यहाँ भरेंगे तो ऐप लीटर जोड़ देगा।|डिलिव्हरीची माहिती येथे भरल्यास ॲप लिटरची बेरीज करेल.
Add tanker delivery|टैंकर की जानकारी जोड़ें|टँकरची माहिती जोडा
Fuel delivery|ईंधन की डिलीवरी|इंधनाची डिलिव्हरी
Supplier / tanker|सप्लायर / टैंकर|पुरवठादार / टँकर
Invoice / challan number|बिल / चालान नंबर|बिल / चलन क्रमांक
Quantity (L)|मात्रा (लीटर)|प्रमाण (लिटर)
Fuel|ईंधन|इंधन
Payment|भुगतान|पेमेंट
Payment method|भुगतान का तरीका|पेमेंटचा प्रकार
Cash|नकद|रोख
Card|कार्ड|कार्ड
Amount (₹)|रकम (₹)|रक्कम (₹)
Receipt / transaction reference|रसीद / भुगतान नंबर|पावती / पेमेंट क्रमांक
Paid to|किसे पैसे दिए|कोणाला पैसे दिले
Expense description|पैसे किस काम पर खर्च हुए|पैसे कशासाठी खर्च झाले
Notes|नोट|नोंद
Add entry|जानकारी जोड़ें|माहिती जोडा
Remove entry|यह जानकारी हटाएँ|ही माहिती काढा
My till|मेरा कैश बॉक्स|माझा कॅश बॉक्स
Open your till|अपना कैश बॉक्स शुरू करें|तुमचा कॅश बॉक्स सुरू करा
Your till is open.|आपका कैश बॉक्स शुरू है।|तुमचा कॅश बॉक्स सुरू आहे.
Your till is closed.|आपका कैश बॉक्स बंद है।|तुमचा कॅश बॉक्स बंद आहे.
All tills are closed.|सभी कैश बॉक्स बंद हैं।|सर्व कॅश बॉक्स बंद आहेत.
Open your till when you start handling cash.|नकद लेने से पहले अपना कैश बॉक्स शुरू करें।|रोख पैसे घेण्याआधी तुमचा कॅश बॉक्स सुरू करा.
Open till|कैश बॉक्स शुरू करें|कॅश बॉक्स सुरू करा
Save till|कैश की जानकारी सेव करें|रोख रक्कम जतन करा
Close till|कैश बॉक्स बंद करें|कॅश बॉक्स बंद करा
Reopen till|कैश बॉक्स फिर खोलें|कॅश बॉक्स पुन्हा उघडा
Opening cash|शुरू में नकद|सुरुवातीची रोख
Cash collected|नकद मिला|मिळालेली रोख
Enter cash payments|नकद भुगतान भरें|रोख पेमेंट भरा
Cash from customers|ग्राहकों से मिले नकद पैसे|ग्राहकांकडून मिळालेली रोख
Cash counted at the end|आखिर में गिने पैसे|शेवटी मोजलेली रोख
Till expenses|नकद खर्च|रोख खर्च
Closing cash count|आखिर में गिने पैसे|शेवटी मोजलेली रोख
Counted cash|गिने हुए पैसे|मोजलेली रोख
Actual cash counted (₹)|गिने हुए पैसे (₹)|मोजलेली रोख (₹)
Expected cash|कितना नकद होना चाहिए|किती रोख असायला हवी
Difference|फ़र्क|फरक
Cash difference|नकद में फ़र्क|रोख रकमेतील फरक
Count cash|नकद गिनें|रोख मोजा
Count notes and coins|नोट और सिक्के गिनें|नोटा आणि नाणी मोजा
Enter how many notes or coins you have of each value. The app adds them up.|हर तरह के नोट या सिक्के कितने हैं, भरें। ऐप रकम जोड़ देगा।|प्रत्येक प्रकारच्या नोटा किंवा नाणी किती आहेत ते भरा. ॲप रक्कम जोडेल.
Other cash (₹)|बाकी नकद (₹)|बाकी रोख (₹)
Use counted total|गिनी हुई रकम भरें|मोजलेली रक्कम भरा
Count the cash in your till when you start. At the end, count all the cash in the till again, including the cash you started with.|शुरू में कैश बॉक्स के पैसे गिनें। आखिर में बॉक्स के सारे पैसे गिनें। शुरू के पैसे भी इसमें शामिल हैं।|सुरुवातीला कॅश बॉक्समधले पैसे मोजा. शेवटी बॉक्समधले सर्व पैसे पुन्हा मोजा. त्यात सुरुवातीचे पैसेही येतात.
Cash payment and expense details (optional)|नकद भुगतान और खर्च की जानकारी (ज़रूरी नहीं)|रोख पेमेंट आणि खर्चाची माहिती (ऐच्छिक)
Expense note (optional)|खर्च का नोट (ज़रूरी नहीं)|खर्चाची नोंद (ऐच्छिक)
Cash batches|अलग-अलग नकद भुगतान|वेगवेगळे रोख पेमेंट
Till expense entries|नकद खर्च की जानकारी|रोख खर्चाची माहिती
List cash payments here if you want the app to add them up.|अलग-अलग नकद भुगतान यहाँ भरें। ऐप जोड़ देगा।|वेगवेगळे रोख पेमेंट येथे भरा. ॲप बेरीज करेल.
List money spent from this till if you want the app to add it up.|इस कैश बॉक्स से किए खर्च यहाँ भरें। ऐप जोड़ देगा।|या कॅश बॉक्समधून केलेले खर्च येथे भरा. ॲप बेरीज करेल.
Tap Save till to keep these changes. Tap Close till when you’re done for the shift.|बदलाव रखने के लिए कैश की जानकारी सेव करें। काम खत्म हो तो कैश बॉक्स बंद करें।|बदल जतन करण्यासाठी रोख रक्कम जतन करा दाबा. काम संपल्यावर कॅश बॉक्स बंद करा.
Count the cash in your till and enter the amount. Enter 0 if the till is empty.|कैश बॉक्स में पैसे गिनकर भरें। खाली है तो 0 डालें।|कॅश बॉक्समधले पैसे मोजून भरा. रिकामा असेल तर 0 टाका.
Shift note (optional)|शिफ्ट का नोट (ज़रूरी नहीं)|शिफ्टची नोंद (ऐच्छिक)
Tell the owner about anything that needs attention|मालिक को ज़रूरी बात बताएँ|मालकाला महत्त्वाची गोष्ट सांगा
Shift totals|शिफ्ट का हिसाब|शिफ्टचा हिशोब
Sales from the meters|मीटर के हिसाब से बिक्री|मीटरप्रमाणे विक्री
Cash + UPI + card|नकद + UPI + कार्ड|रोख + UPI + कार्ड
Payments minus sales|मिले पैसे घटा बिक्री|मिळालेले पैसे वजा विक्री
The owner records fuel given on credit and checks any difference.|मालिक उधार की बिक्री लिखते हैं और फ़र्क देखते हैं।|मालक उधारीची विक्री नोंदवतात आणि फरक तपासतात.
Cash you counted minus expected cash|गिने हुए पैसे घटा जितने होने चाहिए|मोजलेले पैसे वजा असायला हवी ती रक्कम
Review entries|जानकारी जाँचें|माहिती तपासा
Tap Review entries to check your work before sending it.|मालिक को भेजने से पहले जानकारी जाँचें दबाएँ।|मालकाला पाठवण्याआधी माहिती तपासा दाबा.
Review shift entries|शिफ्ट की जानकारी जाँचें|शिफ्टची माहिती तपासा
Nozzle|नोज़ल|नोझल
Opening|शुरू में|सुरुवातीला
Closing|आखिर में|शेवटी
Back to entries|जानकारी पर लौटें|माहितीवर परत जा
Submit shift closing|शिफ्ट बंद करके भेजें|शिफ्ट बंद करून पाठवा
Tap Submit shift closing when the numbers are right. This sends the shift to the owner and closes it.|नंबर सही हों तो शिफ्ट बंद करके भेजें दबाएँ। जानकारी मालिक के पास जाएगी।|आकडे बरोबर असतील तर शिफ्ट बंद करून पाठवा दाबा. माहिती मालकाकडे जाईल.
If the owner asks about a shift, read the question and send your answer below.|मालिक ने शिफ्ट के बारे में पूछा है तो सवाल पढ़ें और नीचे जवाब भेजें।|मालकाने शिफ्टबद्दल विचारले असेल तर प्रश्न वाचा आणि खाली उत्तर पाठवा.
If the owner has a question about a shift, you’ll see it here.|शिफ्ट के बारे में मालिक का सवाल यहाँ दिखेगा।|शिफ्टबद्दल मालकाचा प्रश्न येथे दिसेल.
No requests from the owner|अभी मालिक का कोई सवाल नहीं है|सध्या मालकाचा प्रश्न नाही
Your answer and any corrected numbers|अपना जवाब और सही नंबर|तुमचे उत्तर आणि दुरुस्त आकडे
Send answer|जवाब भेजें|उत्तर पाठवा
Please reply|जवाब दें|उत्तर द्या
Awaiting owner|मालिक के जवाब का इंतज़ार|मालकाच्या उत्तराची वाट पाहत आहे
Closed|बंद|बंद
Open|चालू|चालू
On|चालू|चालू
Off|बंद|बंद
Use an app like Google Authenticator to get a code when you sign in.|लॉग इन का कोड पाने के लिए Google Authenticator जैसा ऐप इस्तेमाल करें।|लॉग इनचा कोड मिळवण्यासाठी Google Authenticator सारखे ॲप वापरा.
Two-step verification|लॉग इन की दोहरी सुरक्षा|लॉग इनची दोन टप्प्यांची सुरक्षा
Enter your password to set up or turn off sign-in codes.|लॉग इन कोड चालू या बंद करने के लिए पासवर्ड डालें।|लॉग इनचे कोड सुरू किंवा बंद करण्यासाठी पासवर्ड टाका.
Current password|अभी का पासवर्ड|सध्याचा पासवर्ड
Set up authenticator|लॉग इन कोड चालू करें|लॉग इनचे कोड सुरू करा
Turn off verification|लॉग इन कोड बंद करें|लॉग इनचे कोड बंद करा
Ask the owner to help set this up.|इसे चालू करने के लिए मालिक से मदद लें।|हे सुरू करण्यासाठी मालकाची मदत घ्या.
Authenticator setup is unavailable|अभी लॉग इन कोड चालू नहीं कर सकते|सध्या लॉग इनचे कोड सुरू करता येत नाहीत
Scan the QR code|QR कोड स्कैन करें|QR कोड स्कॅन करा
Keep this code private.|यह कोड किसी को न दें।|हा कोड कोणालाही देऊ नका.
Use a setup key|सेटअप की इस्तेमाल करें|सेटअप की वापरा
Setup key|सेटअप की|सेटअप की
Copy key|की कॉपी करें|की कॉपी करा
Copied|कॉपी हो गया|कॉपी झाली
Enter the 6-digit code you see in the app|ऐप में दिख रहे 6 अंकों का कोड डालें|ॲपमध्ये दिसणारा 6 अंकी कोड टाका
Six-digit code|6 अंकों का कोड|6 अंकी कोड
Turn on verification|सुरक्षा चालू करें|सुरक्षा सुरू करा
Save your recovery codes|बैकअप कोड संभालकर रखें|बॅकअप कोड जपून ठेवा
Recovery codes|बैकअप कोड|बॅकअप कोड
I saved my codes. Sign in|कोड रख लिए। लॉग इन करें|कोड जपून ठेवले. लॉग इन करा
Read a document|रसीद या पर्ची पढ़ें|पावती किंवा पर्ची वाचा
Document type|फ़ाइल में क्या है?|फाइलमध्ये काय आहे?
Fuel delivery challan|ईंधन का चालान|इंधनाचे चलन
Till expense receipt|नकद खर्च की रसीद|रोख खर्चाची पावती
Choose a photo or PDF|फ़ोटो या PDF चुनें|फोटो किंवा PDF निवडा
Or paste document text|या पर्ची का लिखा हुआ हिस्सा पेस्ट करें|किंवा पर्चीतील मजकूर पेस्ट करा
Paste document text|पर्ची का लिखा हुआ हिस्सा पेस्ट करें|पर्चीतील मजकूर पेस्ट करा
Extract for review|फ़ाइल पढ़ें और जानकारी दिखाएँ|फाइल वाचा आणि माहिती दाखवा
Check the numbers against the receipt or delivery slip before saving.|सेव करने से पहले नंबर पर्ची से मिलाएँ।|जतन करण्याआधी आकडे पर्चीशी जुळतात का तपासा.
Check the numbers against the file. Fill in any blanks before saving.|फ़ाइल से नंबर मिलाएँ। खाली जगह भरकर सेव करें।|आकडे फाइलशी तपासा. जतन करण्याआधी रिकाम्या जागा भरा.
Review extracted expense|रसीद का खर्च जाँचें|पावतीचा खर्च तपासा
Review extracted delivery|डिलीवरी की जानकारी जाँचें|डिलिव्हरीची माहिती तपासा
Reference|रसीद या पर्ची नंबर|पावती किंवा पर्ची क्रमांक
Description|किस बात की पर्ची है?|पर्ची कशाची आहे?
Add to My till|मेरे कैश बॉक्स में जोड़ें|माझा कॅश बॉक्समध्ये जोडा
Add to shift draft|शिफ्ट में जोड़ें|शिफ्टमध्ये जोडा
Import figures|फ़ाइल से जानकारी जोड़ें|फाइलमधून माहिती जोडा
Import shift figures|शिफ्ट की फ़ाइल जोड़ें|शिफ्टची फाइल जोडा
Import CSV file|CSV फ़ाइल जोड़ें|CSV फाइल जोडा
Import type|फ़ाइल में क्या है?|फाइलमध्ये काय आहे?
Nozzle meter readings|नोज़ल की मीटर रीडिंग|नोझलचे मीटर रीडिंग
Cash / UPI / card collections|नकद / UPI / कार्ड से मिले पैसे|रोख / UPI / कार्डने मिळालेले पैसे
Date format|तारीख लिखने का तरीका|तारीख लिहिण्याची पद्धत
Or paste CSV|या CSV का लिखा हुआ हिस्सा पेस्ट करें|किंवा CSV मधला मजकूर पेस्ट करा
Download CSV template|CSV का नमूना डाउनलोड करें|CSV चा नमुना डाउनलोड करा
Match the file columns (optional)|फ़ाइल के कॉलम मिलाएँ (ज़रूरी नहीं)|फाइलचे कॉलम जुळवा (ऐच्छिक)
Match for me|अपने आप मिलाएँ|आपोआप जुळवा
Preview import|पहले जानकारी देखें|आधी माहिती पाहा
Confirm import|फ़ाइल की जानकारी जोड़ें|फाइलची माहिती जोडा
Select all available rows|सभी लाइनें चुनें|सर्व ओळी निवडा
Add selected figures to shift|चुनी हुई जानकारी शिफ्ट में जोड़ें|निवडलेली माहिती शिफ्टमध्ये जोडा
No figures available for this shift|इस शिफ्ट की कोई फ़ाइल नहीं है|या शिफ्टची फाइल उपलब्ध नाही
Close dialog|यह विंडो बंद करें|ही विंडो बंद करा
Try again|फिर कोशिश करें|पुन्हा प्रयत्न करा
Connect to your station|इंटरनेट से जुड़ें|इंटरनेटशी जोडा
Turn on Wi-Fi or mobile data and tap Try again. If you were saving something, check whether it went through before trying again.|Wi-Fi या मोबाइल डेटा चालू करें और फिर कोशिश करें दबाएँ। अगर कुछ सेव कर रहे थे, तो दोबारा कोशिश से पहले देखें कि वह सेव हुआ या नहीं।|Wi-Fi किंवा मोबाइल डेटा सुरू करा आणि पुन्हा प्रयत्न करा दाबा. काही जतन करत असाल तर पुन्हा प्रयत्न करण्याआधी ते जतन झाले का ते पाहा.
This tab has unsaved till entries.|इस स्क्रीन पर कैश की जानकारी अभी सेव नहीं हुई है।|या स्क्रीनवरची रोख रक्कम अजून जतन झाली नाही.
Checking tills…|कैश बॉक्स देख रहे हैं…|कॅश बॉक्स तपासत आहोत…
Unsaved entries restored from this tab.|इस स्क्रीन की बाकी जानकारी वापस आ गई है।|या स्क्रीनवरची न जतन केलेली माहिती परत आली आहे.
All dates|सभी तारीखें|सर्व तारखा
Number of rows|लाइनों की गिनती|ओळींची संख्या
CSV file|CSV फ़ाइल|CSV फाइल
Your session has expired. Sign in again.|आपका लॉग इन खत्म हो गया है। फिर लॉग इन करें।|तुमचे लॉग इन संपले आहे. पुन्हा लॉग इन करा.
Sign-in details are incorrect.|मोबाइल नंबर या पासवर्ड सही नहीं है।|मोबाइल नंबर किंवा पासवर्ड चुकीचा आहे.
Could not reach Tuljai Petroleum. Check your connection and try again.|इंटरनेट कनेक्शन देखें और फिर कोशिश करें।|इंटरनेट तपासा आणि पुन्हा प्रयत्न करा.
Check these numbers. If something is wrong, tap Back to entries.|नंबर जाँचें। कुछ गलत है तो जानकारी पर लौटें दबाएँ।|आकडे तपासा. काही चुकले असेल तर माहितीवर परत जा दाबा.
Request|सवाल|प्रश्न
Manager response|मैनेजर का जवाब|मॅनेजरचे उत्तर
Owner resolution|मालिक का जवाब|मालकाचे उत्तर
Install Tuljai Petroleum|Tuljai Petroleum ऐप इंस्टॉल करें|Tuljai Petroleum ॲप इन्स्टॉल करा
Open this page in Safari. Tap Share, then Add to Home Screen, then Add. Open Tuljai Manager from its new icon.|यह पेज Safari में खोलें। Share, फिर Add to Home Screen और फिर Add दबाएँ। होम स्क्रीन पर नए Tuljai Manager आइकन से ऐप खोलें।|हे पान Safari मध्ये उघडा. Share, मग Add to Home Screen आणि Add दाबा. होम स्क्रीनवरील नवीन Tuljai Manager चिन्हातून ॲप उघडा.
Open your browser menu and tap Install app or Add to Home screen to install Tuljai Manager.|Tuljai Manager इंस्टॉल करने के लिए ब्राउज़र मेन्यू में Install app या Add to Home screen दबाएँ।|Tuljai Manager इन्स्टॉल करण्यासाठी ब्राउझरच्या मेनूमध्ये Install app किंवा Add to Home screen दाबा.
Offline · Reconnect before saving changes. Keep this page open to retain your entries.|इंटरनेट बंद है। जानकारी सेव करने के लिए इंटरनेट चालू करें। तब तक यह पेज खुला रखें।|इंटरनेट बंद आहे. माहिती जतन करण्यासाठी इंटरनेट सुरू करा. तोपर्यंत हे पान उघडे ठेवा.
Loading Tuljai Petroleum…|Tuljai Petroleum खुल रहा है…|Tuljai Petroleum उघडत आहे…
Scan a QR code|Scan a QR code (QR कोड स्कैन करें)|Scan a QR code (QR कोड स्कॅन करा)
Open Google Authenticator on your phone, tap + and choose|फ़ोन में Google Authenticator खोलें। + दबाएँ और यह विकल्प चुनें|फोनवर Google Authenticator उघडा. + दाबा आणि हा पर्याय निवडा
. Keep this code private.|। यह कोड किसी को न दें।|. हा कोड कोणालाही देऊ नका.
On the same phone, tap Copy key. In Google Authenticator, tap +, then Enter a setup key. Paste it and name the account Tuljai Petroleum. Choose Time based if asked.|इसी फ़ोन पर की कॉपी करें दबाएँ। Google Authenticator में + दबाएँ और Enter a setup key चुनें। की पेस्ट करें और खाते का नाम Tuljai Petroleum रखें। पूछा जाए तो Time based चुनें।|याच फोनवर की कॉपी करा दाबा. Google Authenticator मध्ये + दाबा आणि Enter a setup key निवडा. की पेस्ट करा आणि खात्याचे नाव Tuljai Petroleum ठेवा. विचारल्यास Time based निवडा.
Keep these somewhere private. If you lose access to Google Authenticator, use one of these codes to sign in. Each code works once.|ये कोड सुरक्षित रखें। Google Authenticator न खुले तो इनमें से एक कोड से लॉग इन करें। हर कोड एक बार काम करता है।|हे कोड सुरक्षित ठेवा. Google Authenticator वापरता आले नाही तर यापैकी एक कोड वापरून लॉग इन करा. प्रत्येक कोड एकदाच वापरता येतो.
Close cash counter|नकद गिनने की विंडो बंद करें|रोख मोजण्याची विंडो बंद करा
This shift may have been submitted. Use Refresh shift to check.|हो सकता है शिफ्ट भेजी जा चुकी हो। जाँचने के लिए नई जानकारी देखें दबाएँ।|शिफ्ट पाठवली गेली असू शकते. तपासण्यासाठी नवीन माहिती पाहा दाबा.
The previous shift has already been submitted.|पिछली शिफ्ट भेजी जा चुकी है।|मागील शिफ्ट पाठवली आहे.
Restored unsaved entries from this tab|इस स्क्रीन की बाकी जानकारी वापस आ गई है|या स्क्रीनवरची न जतन केलेली माहिती परत आली आहे
Other nozzles still need opening readings before the station shift can be submitted.|शिफ्ट भेजने से पहले बाकी नोज़ल की शुरू की रीडिंग भरें।|शिफ्ट पाठवण्याआधी बाकी नोझलचे सुरुवातीचे रीडिंग भरा.
Other nozzles still need valid closing readings before the station shift can be submitted.|शिफ्ट भेजने से पहले बाकी नोज़ल की सही आखिरी रीडिंग भरें।|शिफ्ट पाठवण्याआधी बाकी नोझलचे योग्य शेवटचे रीडिंग भरा.
Entry sections|जानकारी भरने के हिस्से|माहिती भरण्याचे भाग
Record only expenses paid from this shift’s cash.|सिर्फ़ इस शिफ्ट के नकद से किया गया खर्च लिखें।|फक्त या शिफ्टच्या रोख रकमेतून झालेला खर्च लिहा.
Individual expenses (optional)|अलग-अलग खर्च (ज़रूरी नहीं)|वेगवेगळे खर्च (ऐच्छिक)
Expense note|खर्च किस बात का है?|खर्च कशासाठी केला?
Check or write down your unsaved figures first. Loading the saved entries replaces the edits on this page.|जो नंबर अभी सेव नहीं हैं, उन्हें पहले देखें या लिख लें। सेव की हुई जानकारी खोलने पर इस पेज के बदलाव हट जाएँगे।|जतन न केलेले आकडे आधी तपासा किंवा लिहून ठेवा. जतन केलेली माहिती उघडल्यावर या पानावरील बदल मिटतील.
Load unsaved entries from this tab|इस स्क्रीन पर पहले भरी जानकारी वापस लाएँ|या स्क्रीनवर आधी भरलेली माहिती परत आणा
Discard unsaved till entries|कैश की जानकारी हटाएँ जो अभी सेव नहीं हुई|जतन न केलेली रोख माहिती काढा
Reference ·|पर्ची नंबर ·|पर्ची क्रमांक ·
Manager’s shift notes|शिफ्ट के नोट|शिफ्टच्या नोंदी
Authenticator setup QR code|लॉग इन कोड चालू करने वाला QR कोड|लॉग इनचे कोड सुरू करण्यासाठी QR कोड
Wait for your authenticator to show a new code before signing in again.|ऐप में नया कोड दिखने पर फिर लॉग इन करें।|ॲपमध्ये नवीन कोड दिसल्यावर पुन्हा लॉग इन करा.
Choose your shift and enter your opening cash. If the shift is already running, tap Join open shift.|अपनी शिफ्ट चुनें और शुरू के नकद पैसे भरें। शिफ्ट पहले से चल रही है तो उसमें जुड़ें।|तुमची शिफ्ट निवडा आणि सुरुवातीची रोख रक्कम भरा. शिफ्ट आधीच चालू असेल तर त्यात सामील व्हा.
Choose your shift|अपनी शिफ्ट चुनें|तुमची शिफ्ट निवडा
Resume shift|शिफ्ट जारी रखें|शिफ्ट पुढे सुरू ठेवा
In progress|चालू है|चालू आहे
Finish your current shift before starting another.|दूसरी शिफ्ट शुरू करने से पहले यह शिफ्ट पूरी करें।|दुसरी शिफ्ट सुरू करण्याआधी ही शिफ्ट पूर्ण करा.
Other nozzles|बाकी नोज़ल|इतर नोझल
MS (Petrol)|MS (पेट्रोल)|MS (पेट्रोल)
HSD (Diesel)|HSD (डीज़ल)|HSD (डिझेल)
MS (Petrol) sold|बिका MS (पेट्रोल)|विकलेले MS (पेट्रोल)
HSD (Diesel) sold|बिका HSD (डीज़ल)|विकलेले HSD (डिझेल)
HP Pay collected (₹)|HP Pay से मिले पैसे (₹)|HP Pay ने मिळालेले पैसे (₹)
DT Plus collected (₹)|DT Plus से मिले पैसे (₹)|DT Plus ने मिळालेले पैसे (₹)
HP Pay collected|HP Pay से मिले पैसे|HP Pay ने मिळालेले पैसे
DT Plus collected|DT Plus से मिले पैसे|DT Plus ने मिळालेले पैसे
Enter each payment total once. Enter cash in My till.|हर तरह के भुगतान की रकम एक बार भरें। नकद पैसे मेरे कैश बॉक्स में भरें।|प्रत्येक प्रकारच्या पेमेंटची रक्कम एकदाच भरा. रोख रक्कम माझा कॅश बॉक्समध्ये भरा.
Enter the total for each way customers paid during this shift.|इस शिफ्ट में हर तरह के भुगतान की कुल रकम भरें।|या शिफ्टमधील प्रत्येक प्रकारच्या पेमेंटची एकूण रक्कम भरा.
Total payments received|कुल मिले पैसे|मिळालेले एकूण पैसे
Review my work|अपना काम जाँचें|तुमचे काम तपासा
Review your nozzles and till before you finish.|काम खत्म करने से पहले अपने नोज़ल और कैश बॉक्स की जानकारी जाँचें।|काम पूर्ण करण्याआधी तुमचे नोझल आणि कॅश बॉक्स तपासा.
Check your meter readings and cash count, then tap Finish my work.|मीटर की रीडिंग और गिनी हुई रकम जाँचें, फिर मेरा काम पूरा दबाएँ।|मीटर रीडिंग आणि मोजलेली रोख रक्कम तपासा, मग माझे काम पूर्ण दाबा.
Open My till and close your till before finishing.|काम खत्म करने से पहले मेरा कैश बॉक्स खोलें और कैश बॉक्स बंद करें।|काम पूर्ण करण्याआधी माझा कॅश बॉक्स उघडा आणि कॅश बॉक्स बंद करा.
Save your entries online before finishing.|काम खत्म करने से पहले इंटरनेट चालू करके जानकारी सेव करें।|काम पूर्ण करण्याआधी इंटरनेट सुरू करून माहिती जतन करा.
Add the opening readings for your nozzles.|अपने नोज़ल की शुरू की रीडिंग भरें।|तुमच्या नोझलचे सुरुवातीचे रीडिंग भरा.
Finish my work|मेरा काम पूरा|माझे काम पूर्ण
Your work is saved. The owner can finish the station shift.|आपकी जानकारी सेव हो गई। मालिक स्टेशन की शिफ्ट बंद कर सकते हैं।|तुमची माहिती जतन झाली. मालक स्टेशनची शिफ्ट बंद करू शकतात.
Shift|शिफ्ट|शिफ्ट
Back|वापस|मागे
The station shift is already open. Choose your nozzles to join.|स्टेशन की शिफ्ट चल रही है। जुड़ने के लिए अपने नोज़ल चुनें।|स्टेशनची शिफ्ट चालू आहे. सामील होण्यासाठी तुमचे नोझल निवडा.
Choose nozzles|नोज़ल चुनें|नोझल निवडा
Find open shift|चल रही शिफ्ट देखें|चालू शिफ्ट शोधा
Choose your machines and nozzles|अपनी मशीन और नोज़ल चुनें|तुमची मशीन आणि नोझल निवडा
Open a machine and tick the nozzles you will use.|मशीन खोलें और जिन नोज़ल से काम करेंगे उन पर सही का निशान लगाएँ।|मशीन उघडा आणि वापरणार असलेल्या नोझलवर खूण करा.
Ask the owner to add nozzles in Station settings.|मालिक से कहें कि स्टेशन सेटिंग में नोज़ल जोड़ें।|मालकाला स्टेशनच्या सेटिंगमध्ये नोझल जोडायला सांगा.
Enter opening readings|शुरू की रीडिंग भरें|सुरुवातीचे रीडिंग भरा
Check the readings shown. Enter any missing readings before you start selling fuel.|दिख रही रीडिंग जाँचें। जो रीडिंग खाली हैं, उन्हें बिक्री शुरू करने से पहले भरें।|दिसणारे रीडिंग तपासा. विक्री सुरू करण्याआधी रिकामे रीडिंग भरा.
Enter the reading shown on each meter before you start selling fuel.|ईंधन बेचने से पहले हर मीटर पर दिख रही रीडिंग भरें।|इंधन विकायला सुरुवात करण्यापूर्वी प्रत्येक मीटरवर दिसणारे रीडिंग भरा.
Previous closing reading|पिछली शिफ्ट की आखिरी रीडिंग|मागील शिफ्टचे शेवटचे रीडिंग
Enter the opening readings for the nozzles you selected.|चुने हुए नोज़ल की शुरू की रीडिंग भरें।|निवडलेल्या नोझलचे सुरुवातीचे रीडिंग भरा.
There is no open shift yet. Choose your shift to start.|अभी कोई शिफ्ट नहीं चल रही। शुरू करने के लिए अपनी शिफ्ट चुनें।|सध्या शिफ्ट चालू नाही. सुरू करण्यासाठी तुमची शिफ्ट निवडा.
The station shift changed. Check the shift before continuing.|स्टेशन की शिफ्ट बदल गई। आगे जाने से पहले शिफ्ट जाँचें।|स्टेशनची शिफ्ट बदलली आहे. पुढे जाण्याआधी शिफ्ट तपासा.
Your work is finished|आपका काम पूरा हो गया|तुमचे काम पूर्ण झाले
The owner can complete any missing readings in Operations.|मालिक बची हुई रीडिंग Operations में भर सकते हैं।|मालक उरलेले रीडिंग Operations मध्ये भरू शकतात.
Check shift status|शिफ्ट की स्थिति देखें|शिफ्टची स्थिती पाहा
Return to entries|जानकारी पर लौटें|माहितीवर परत जा
Shift closed. You can choose the next shift.|शिफ्ट बंद हो गई। अब अगली शिफ्ट चुन सकते हैं।|शिफ्ट बंद झाली. आता पुढची शिफ्ट निवडू शकता.
Check any unsaved figures before choosing the next shift.|अगली शिफ्ट चुनने से पहले वे नंबर जाँचें जो सेव नहीं हुए।|पुढची शिफ्ट निवडण्याआधी जतन न केलेले आकडे तपासा.
Your work is finished. You can choose your next shift.|आपका काम पूरा हो गया। अब अगली शिफ्ट चुन सकते हैं।|तुमचे काम पूर्ण झाले. आता पुढची शिफ्ट निवडू शकता.
Closing readings|आखिरी मीटर रीडिंग|शेवटचे मीटर रीडिंग
Enter the meter reading for each nozzle when you finish selling fuel.|बिक्री खत्म होने पर हर नोज़ल की मीटर रीडिंग भरें।|विक्री संपल्यावर प्रत्येक नोझलचे मीटर रीडिंग भरा.
Enter each payment total once. You will enter cash on the till page.|हर तरह के भुगतान की रकम एक बार भरें। नकद रकम कैश बॉक्स की स्क्रीन पर भरें।|प्रत्येक प्रकारच्या पेमेंटची रक्कम एकदाच भरा. रोख रक्कम कॅश बॉक्सच्या स्क्रीनवर भरा.
Close your till|अपना कैश बॉक्स बंद करें|तुमचा कॅश बॉक्स बंद करा
Check opening cash, enter any cash expenses, then count the cash in your till.|शुरू की नकद रकम जाँचें, नकद खर्च भरें, फिर कैश बॉक्स के पैसे गिनें।|सुरुवातीची रोख रक्कम तपासा, रोख खर्च भरा आणि मग कॅश बॉक्समधले पैसे मोजा.
Check opening cash|शुरू की नकद रकम जाँचें|सुरुवातीची रोख रक्कम तपासा
Shift note|शिफ्ट का नोट|शिफ्टची नोंद
Leave this blank if there is nothing to tell the owner.|मालिक को कुछ बताना नहीं है तो इसे खाली छोड़ें।|मालकाला काही सांगायचे नसेल तर हे रिकामे ठेवा.
Review and finish|जाँचें और काम पूरा करें|तपासा आणि काम पूर्ण करा
Check your entries before finishing the shift.|काम खत्म करने से पहले भरी हुई जानकारी जाँचें।|काम संपवण्याआधी भरलेली माहिती तपासा.
Station totals|स्टेशन का कुल हिसाब|स्टेशनचा एकूण हिशोब
Save and next|सेव करें और आगे जाएँ|जतन करा आणि पुढे जा
Next|आगे जाएँ|पुढे जा
Enter opening cash|शुरू के नकद पैसे भरें|सुरुवातीची रोख रक्कम भरा
More actions|और विकल्प|आणखी पर्याय
Opening cash and cash batches|शुरू के नकद पैसे और अलग-अलग नकद भुगतान|सुरुवातीचे रोख पैसे आणि वेगवेगळे रोख पेमेंट
Leave this blank if you paid nothing from the till.|कैश बॉक्स से कोई खर्च नहीं किया तो खाली छोड़ें।|कॅश बॉक्समधून खर्च केला नसेल तर रिकामे ठेवा.
Expense details (optional)|खर्च की जानकारी (ज़रूरी नहीं)|खर्चाची माहिती (ऐच्छिक)
Count the cash|नकद पैसे गिनें|रोख पैसे मोजा
Count all the cash in your till, including the cash you started with.|कैश बॉक्स के सारे पैसे गिनें। शुरू के पैसे भी गिनें।|कॅश बॉक्समधले सर्व पैसे मोजा. सुरुवातीचे पैसेही मोजा.
Your shift is closed. Choose your next shift.|आपकी शिफ्ट बंद हो गई। अब अगली शिफ्ट चुनें।|तुमची शिफ्ट बंद झाली. आता पुढची शिफ्ट निवडा.
In use|इस्तेमाल में है|वापरात आहे
`;

const managerTranslations = new Map(managerPhrases.trim().split("\n").map(line => {
  const [en, hi, mr] = line.split("|");
  return [en, {en, hi, mr}];
}));
const managerPatterns = [
  [/^Step (\d+) of (\d+)$/, "कदम $1 / $2", "टप्पा $1 / $2"],
  [/^Shift #(\d+) is still open for the station\. You can start the next shift after this one is closed\.$/, "स्टेशन की शिफ्ट #$1 अभी चालू है। यह बंद होने के बाद अगली शिफ्ट शुरू करें।", "स्टेशनची शिफ्ट #$1 अजून चालू आहे. ती बंद झाल्यावर पुढची शिफ्ट सुरू करा."],
  [/^M(\d+) · Machine \1$/, "M$1 · मशीन $1", "M$1 · मशीन $1"],
  [/^Shift 1 · 8 am to 2 pm(.*)$/, "शिफ्ट 1 · सुबह 8 से दोपहर 2 बजे$1", "शिफ्ट 1 · सकाळी 8 ते दुपारी 2$1"],
  [/^Shift 2 · 2 pm to 8 pm(.*)$/, "शिफ्ट 2 · दोपहर 2 से रात 8 बजे$1", "शिफ्ट 2 · दुपारी 2 ते रात्री 8$1"],
  [/^Shift 3 · 8 pm to 8 am(.*)$/, "शिफ्ट 3 · रात 8 से सुबह 8 बजे$1", "शिफ्ट 3 · रात्री 8 ते सकाळी 8$1"],
  [/^(.+) has a new opening reading\. Go back and tap Refresh readings\.$/, "$1 की नई रीडिंग आ गई है। वापस जाएँ और रीडिंग फिर से लोड करें।", "$1 चे नवीन रीडिंग आले आहे. मागे जा आणि रीडिंग पुन्हा उघडा."],
  [/^(.+) opening reading$/, "$1 शुरू की रीडिंग", "$1 सुरुवातीचे रीडिंग"],
  [/^(.+) closing reading$/, "$1 आखिरी रीडिंग", "$1 शेवटचे रीडिंग"],
  [/^(.+) · (Petrol|Diesel)$/, "$1 · $2", "$1 · $2", 2],
  [/^(₹[\d,]+) × quantity$/, "$1 के नोट या सिक्के", "$1 च्या नोटा किंवा नाणी"],
  [/^Saved entries loaded · (.+)$/, "सेव की हुई जानकारी खुल गई · $1", "जतन केलेली माहिती उघडली · $1"],
  [/^Shift #(\d+) submitted by (.+)\.$/, "$2 ने शिफ्ट #$1 भेजी।", "$2 यांनी शिफ्ट #$1 पाठवली."],
  [/^(\d+) nozzles$/, "$1 नोज़ल", "$1 नोझल"],
  [/^(\d+) selected$/, "$1 चुने गए", "$1 निवडले"],
  [/^(\d+) edits left$/, "$1 बदलाव बाकी", "$1 बदल बाकी"],
  [/^(.+) testing fuel$/, "$1 जाँच में लगा ईंधन", "$1 चाचणीसाठी वापरलेले इंधन"],
  [/^(.+) closing reading \(L\)$/, "$1 आखिरी रीडिंग (लीटर)", "$1 शेवटचे रीडिंग (लिटर)"],
  [/^Add (.+) opening reading$/, "$1 की शुरू की रीडिंग भरें", "$1 चे सुरुवातीचे रीडिंग भरा"],
  [/^(.+) opening reading$/, "$1 की शुरू की रीडिंग", "$1 चे सुरुवातीचे रीडिंग"],
  [/^(Petrol|Diesel) left in tank \(litres\)$/, "टैंक में बचा $1 (लीटर)", "टाकीत उरलेले $1 (लिटर)", 1],
  [/^(Petrol|Diesel) received \(litres\)$/, "मिला $1 (लीटर)", "मिळालेले $1 (लिटर)", 1],
  [/^(Cash|UPI|Card) collected \(₹\)$/, "$1 से मिले पैसे (₹)", "$1 ने मिळालेले पैसे (₹)", 1],

  [/^Opening (.+) · (.+)$/, "शुरू में $1 · $2", "सुरुवातीला $1 · $2"],
  [/^Sold (.+)$/, "बिका $1", "विक्री $1"],
  [/^Saved by (.+)$/, "$1 ने सेव किया", "$1 यांनी जतन केले"],
  [/^Saved (.+)$/, "सेव हुआ $1", "जतन झाले $1"],
  [/^Shift #(\d+)(.*)$/, "शिफ्ट #$1$2", "शिफ्ट #$1$2"],
  [/^(\d+) tills? open for this shift\.(.*)$/, "$1 कैश बॉक्स खुले हैं।$2", "$1 कॅश बॉक्स चालू आहेत.$2"],
  [/^Close every open till before submitting\.(.*)$/, "भेजने से पहले सभी कैश बॉक्स बंद करें।$1", "पाठवण्याआधी सर्व कॅश बॉक्स बंद करा.$1"],
];

let managerButtonMarkup = button => button.innerHTML;

(() => {
  if (location.pathname !== "/manager") return;
  const originals = new WeakMap();
  const attributes = new WeakMap();
  managerButtonMarkup = button => {
    const clone = button.cloneNode(true);
    const original = document.createTreeWalker(button, NodeFilter.SHOW_TEXT);
    const copy = document.createTreeWalker(clone, NodeFilter.SHOW_TEXT);
    while (original.nextNode() && copy.nextNode()) {
      copy.currentNode.data = originals.get(original.currentNode) ?? original.currentNode.data;
    }
    return clone.innerHTML;
  };
  const excluded = "script,style,textarea,[data-manager-language],[translate=no],.account-name,.account-avatar,.header-station";
  let language = "en";
  try { language = localStorage.getItem("tuljai-manager-language") || "en"; } catch {}
  if (!["en", "hi", "mr"].includes(language)) language = "en";
  document.documentElement.lang = language;

  function translate(source) {
    const text = source.trim();
    if (!text || language === "en") return source;
    let translated = managerTranslations.get(text)?.[language];
    if (!translated) {
      for (const [pattern, hi, mr, labelGroup] of managerPatterns) {
        const match = pattern.exec(text);
        if (!match) continue;
        const template = language === "hi" ? hi : mr;
        translated = template.replace(/\$(\d+)/g, (_, group) => {
          const fragment = match[group];
          return Number(group) === labelGroup ? managerTranslations.get(fragment)?.[language] ?? fragment : fragment;
        });
        break;
      }
    }
    if (!translated && text.endsWith(" (₹)")) {
      const label = managerTranslations.get(text.slice(0, -4))?.[language];
      if (label) translated = label + " (₹)";
    }
    return translated ? source.replace(text, () => translated) : source;
  }

  function label(node) {
    if (node.nodeType === Node.TEXT_NODE) {
      if (!node.parentElement || node.parentElement.closest(excluded)) return;
      const original = originals.get(node) ?? node.data;
      originals.set(node, original);
      const translated = translate(original);
      if (translated !== original && node.parentElement instanceof HTMLOptionElement && !node.parentElement.hasAttribute("value")) {
        node.parentElement.value = node.parentElement.value;
      }
      if (node.data !== translated) node.data = translated;
      return;
    }
    if (!(node instanceof Element) || node.closest(excluded)) return;
    const saved = attributes.get(node) ?? {};
    for (const key of ["aria-label", "title", "placeholder"]) {
      const current = node.getAttribute(key);
      if (current === null) continue;
      const original = saved[key]?.translated === current ? saved[key].original : current;
      const translated = translate(original);
      saved[key] = {original, translated};
      if (translated !== current) node.setAttribute(key, translated);
    }
    attributes.set(node, saved);
  }

  function walk(root) {
    label(root);
    if (!(root instanceof Element)) return;
    if (root.matches("[data-manager-language]")) root.value = language;
    const nodes = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT);
    while (nodes.nextNode()) label(nodes.currentNode);
    for (const select of root.querySelectorAll("[data-manager-language]")) select.value = language;
  }

  const settings = {subtree:true, childList:true, characterData:true, attributes:true,
    attributeFilter:["aria-label", "title", "placeholder"]};
  const observer = new MutationObserver(records => {
    observer.disconnect();
    try {
      for (const record of records) {
        if (record.type === "attributes") label(record.target);
        else if (record.type === "characterData") {
          originals.delete(record.target);
          label(record.target);
        } else for (const added of record.addedNodes) walk(added);
      }
    } finally {
      observer.observe(document.body, settings);
    }
  });

  walk(document.body);
  observer.observe(document.body, settings);
  document.body.addEventListener("change", event => {
    if (!event.target.matches("[data-manager-language]")) return;
    const pending = observer.takeRecords();
    for (const record of pending) if (record.type === "characterData") originals.delete(record.target);
    language = event.target.value;
    try { localStorage.setItem("tuljai-manager-language", language); } catch {}
    document.documentElement.lang = language;
    observer.disconnect();
    try { walk(document.body); } finally { observer.observe(document.body, settings); }
  });
})();
